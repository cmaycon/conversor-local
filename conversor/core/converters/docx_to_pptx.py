"""Word -> PowerPoint.

Modo visual: Word -> PDF (motor escolhido) -> slides (uma página por slide).
Modo estrutural: títulos viram slides e o texto vira tópicos editáveis.
"""

from __future__ import annotations

import io
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Emu, Pt

from ..engines import office_to_pdf
from ..formats import ConversionError, ConversionOptions
from . import pdf_to_pptx
from .common import Progress

MAX_BULLETS = 7
MAX_CHARS = 550
MAX_TABLE_ROWS = 12

# Layouts do modelo padrão do python-pptx
LAYOUT_TITLE = 0
LAYOUT_CONTENT = 1
LAYOUT_SECTION = 2
LAYOUT_TITLE_ONLY = 5


# --------------------------------------------------------------------------- #
# Modo visual
# --------------------------------------------------------------------------- #
def convert_visual(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="conversor-") as tmp:
        pdf = Path(tmp) / (src.stem + ".pdf")
        progress(None, f"Gerando PDF intermediário ({options.engine.label})…")
        office_to_pdf(src, pdf, options)
        return pdf_to_pptx.convert(pdf, dst, options, progress)


# --------------------------------------------------------------------------- #
# Modo estrutural
# --------------------------------------------------------------------------- #
@dataclass
class Bullet:
    runs: list[tuple[str, bool, bool]]  # (texto, negrito, itálico)
    level: int = 0

    @property
    def text(self) -> str:
        return "".join(t for t, _, _ in self.runs)


@dataclass
class SlideSpec:
    kind: str  # "title", "section", "content", "table", "image"
    title: str = ""
    subtitle: str = ""
    bullets: list[Bullet] = field(default_factory=list)
    table: list[list[str]] = field(default_factory=list)
    image: bytes | None = None


def _iter_blocks(doc: DocxDocument):
    """Parágrafos e tabelas na ordem em que aparecem no documento."""
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, doc)
        elif child.tag == qn("w:tbl"):
            yield Table(child, doc)


def _heading_level(par: Paragraph) -> int | None:
    name = (par.style.name if par.style is not None else "") or ""
    if name == "Title":
        return 0
    if name.startswith("Heading"):
        try:
            return int(name.split()[-1])
        except ValueError:
            return None
    # Estilos em português (documentos criados no Word em PT-BR)
    if name.startswith("Título"):
        rest = name.replace("Título", "").strip()
        return int(rest) if rest.isdigit() else 0
    outline = par._p.find(qn("w:pPr") + "/" + qn("w:outlineLvl"))
    if outline is not None:
        return int(outline.get(qn("w:val"))) + 1
    return None


def _list_level(par: Paragraph) -> int:
    ilvl = par._p.find(qn("w:pPr") + "/" + qn("w:numPr") + "/" + qn("w:ilvl"))
    if ilvl is not None:
        return min(int(ilvl.get(qn("w:val"))), 4)
    name = (par.style.name if par.style is not None else "") or ""
    if name and name[-1].isdigit() and ("List" in name or "Lista" in name):
        return min(int(name[-1]) - 1, 4)
    return 0


def _images(par: Paragraph) -> list[bytes]:
    blobs = []
    for blip in par._p.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed"))
        part = par.part.related_parts.get(rid) if rid else None
        if part is not None and getattr(part, "content_type", "").startswith("image/"):
            blobs.append(part.blob)
    return blobs


def _bullet(par: Paragraph, level: int) -> Bullet:
    runs = [(r.text, bool(r.bold), bool(r.italic)) for r in par.runs if r.text]
    if not runs:
        runs = [(par.text, False, False)]
    return Bullet(runs, level)


def _plan_slides(doc: DocxDocument, fallback_title: str) -> list[SlideSpec]:
    slides: list[SlideSpec] = []
    current: SlideSpec | None = None
    title_context = fallback_title

    def new_content(title: str) -> SlideSpec:
        nonlocal current
        current = SlideSpec("content", title=title)
        slides.append(current)
        return current

    def ensure_content() -> SlideSpec:
        if current is None or current.kind != "content":
            return new_content(title_context)
        size = sum(len(b.text) for b in current.bullets)
        if len(current.bullets) >= MAX_BULLETS or size >= MAX_CHARS:
            base = current.title.removesuffix(" (cont.)")
            return new_content(base + " (cont.)")
        return current

    def drop_empty_content() -> None:
        """Um título seguido direto de tabela/imagem não precisa de slide próprio."""
        nonlocal current
        if slides and slides[-1].kind == "content" and not slides[-1].bullets:
            slides.pop()
        current = None

    for block in _iter_blocks(doc):
        if isinstance(block, Table):
            drop_empty_content()
            rows = [[cell.text.strip() for cell in row.cells] for row in block.rows]
            rows = [r for r in rows if any(r)]
            for start in range(0, len(rows), MAX_TABLE_ROWS):
                chunk = rows[start:start + MAX_TABLE_ROWS]
                if start and rows:
                    chunk = [rows[0]] + chunk  # repete o cabeçalho
                slides.append(SlideSpec("table", title=title_context, table=chunk))
            current = None
            continue

        par = block
        for blob in _images(par):
            drop_empty_content()
            slides.append(SlideSpec("image", title=title_context, image=blob))

        text = par.text.strip()
        if not text:
            continue
        level = _heading_level(par)
        style = (par.style.name if par.style is not None else "") or ""

        if level == 0:  # Título do documento
            if style in ("Subtitle", "Subtítulo") and slides and slides[-1].kind == "title":
                slides[-1].subtitle = text
                continue
            slides.append(SlideSpec("title", title=text))
            title_context = text
            current = None
        elif style in ("Subtitle", "Subtítulo") and slides and slides[-1].kind == "title":
            slides[-1].subtitle = text
        elif level in (1, 2):
            # Um título 1 seguido direto de um título 2 vira slide de seção
            if current is not None and current.kind == "content" and not current.bullets:
                current.kind = "section"
            title_context = text
            new_content(text)
        elif level is not None:  # Título 3+ vira tópico em negrito
            ensure_content().bullets.append(Bullet([(text, True, False)], 0))
        else:
            ensure_content().bullets.append(_bullet(par, _list_level(par)))

    if current is not None and current.kind == "content" and not current.bullets:
        current.kind = "section"
    return slides


def _fill_title(slide, text: str) -> None:
    if slide.shapes.title is not None:
        slide.shapes.title.text = text


def _content_box(prs, slide):
    """Área útil abaixo do título (em EMU)."""
    left = int(prs.slide_width * 0.06)
    top = int(prs.slide_height * 0.22)
    return left, top, prs.slide_width - 2 * left, int(prs.slide_height * 0.72)


def _render(prs: Presentation, spec: SlideSpec) -> None:
    if spec.kind == "title":
        slide = prs.slides.add_slide(prs.slide_layouts[LAYOUT_TITLE])
        _fill_title(slide, spec.title)
        if spec.subtitle:
            slide.placeholders[1].text = spec.subtitle
        else:
            slide.placeholders[1].element.getparent().remove(slide.placeholders[1].element)
        return

    if spec.kind == "section":
        slide = prs.slides.add_slide(prs.slide_layouts[LAYOUT_SECTION])
        _fill_title(slide, spec.title)
        for ph in list(slide.placeholders):
            if ph.placeholder_format.idx != 0:
                ph.element.getparent().remove(ph.element)
        return

    if spec.kind == "content":
        slide = prs.slides.add_slide(prs.slide_layouts[LAYOUT_CONTENT])
        _fill_title(slide, spec.title)
        tf = slide.placeholders[1].text_frame
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.word_wrap = True
        # Tamanho fixo pelo volume de texto (o "ajustar automaticamente" do
        # PowerPoint encolhe demais e o LibreOffice o calcula diferente).
        chars = sum(len(b.text) for b in spec.bullets) + 60 * len(spec.bullets)
        size = Pt(28 if chars <= 350 else 24 if chars <= 550 else 20)
        for i, bullet in enumerate(spec.bullets):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.level = bullet.level
            for text, bold, italic in bullet.runs:
                run = para.add_run()
                run.text = text
                run.font.bold = bold or None
                run.font.italic = italic or None
                run.font.size = size if bullet.level == 0 else Pt(size.pt - 2)
        return

    slide = prs.slides.add_slide(prs.slide_layouts[LAYOUT_TITLE_ONLY])
    _fill_title(slide, spec.title)
    left, top, width, height = _content_box(prs, slide)

    if spec.kind == "table" and spec.table:
        cols = max(len(r) for r in spec.table)
        row_height = Emu(int(min(457200, height / len(spec.table))))  # até 1,27 cm por linha
        shape = slide.shapes.add_table(
            len(spec.table), cols, left, top, width, Emu(row_height * len(spec.table))
        )
        table = shape.table
        font_size = Pt(18 if len(spec.table) <= 6 else 12)
        for r, row in enumerate(spec.table):
            for c in range(cols):
                cell = table.cell(r, c)
                cell.text = row[c] if c < len(row) else ""
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.size = font_size
        return

    if spec.kind == "image" and spec.image:
        from PIL import Image

        try:
            with Image.open(io.BytesIO(spec.image)) as img:
                iw, ih = img.size
        except Exception:
            return  # formato de imagem que o PowerPoint não lê (ex.: EMF)
        ratio = min(width / iw, height / ih)
        w, h = int(iw * ratio), int(ih * ratio)
        slide.shapes.add_picture(
            io.BytesIO(spec.image), left + (width - w) // 2, top + (height - h) // 2, w, h
        )


def _widescreen_presentation() -> Presentation:
    """Modelo padrão do python-pptx (4:3) esticado para 16:9."""
    prs = Presentation()
    old_width = prs.slide_width
    prs.slide_width = Emu(12192000)
    factor = prs.slide_width / old_width
    containers = [prs.slide_master] + list(prs.slide_layouts)
    for container in containers:
        for shape in container.shapes:
            # Placeholders sem posição própria herdam do slide mestre: não mexer
            if shape.element.xpath("./p:spPr/a:xfrm"):
                shape.left = int(shape.left * factor)
                shape.width = int(shape.width * factor)
    return prs


def convert_structural(
    src: Path, dst: Path, options: ConversionOptions, progress: Progress
) -> list[str]:
    progress(None, "Lendo a estrutura do documento…")
    try:
        doc = Document(str(src))
    except Exception as exc:
        raise ConversionError(f"Não foi possível abrir o documento Word: {exc}") from exc

    specs = _plan_slides(doc, src.stem)
    if not specs:
        raise ConversionError("O documento não tem conteúdo para gerar slides.")

    warnings = []
    if not any(_heading_level(p) for p in doc.paragraphs if p.text.strip()):
        warnings.append(
            "O documento não usa estilos de Título; os slides foram divididos "
            "pela quantidade de texto. Use o modo Visual para manter o layout."
        )

    prs = _widescreen_presentation()
    for i, spec in enumerate(specs):
        progress(i / len(specs), f"Criando slide {i + 1} de {len(specs)}")
        _render(prs, spec)

    progress(1.0, "Salvando apresentação…")
    prs.save(str(dst))
    return warnings
