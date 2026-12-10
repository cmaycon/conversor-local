"""PowerPoint -> Word.

Modo visual: PowerPoint -> PDF (motor escolhido) -> cada slide vira uma
página do Word com a imagem do slide.
Modo estrutural: título do slide vira título no Word, textos viram
parágrafos/tópicos, tabelas e imagens são mantidas.
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_BREAK
from docx.shared import Cm, Emu
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

from ..engines import office_to_pdf
from ..formats import ConversionError, ConversionOptions
from .common import Progress, render_pages

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
SKIP_TYPES = {
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.SLIDE_NUMBER,
    PP_PLACEHOLDER.HEADER,
}


# --------------------------------------------------------------------------- #
# Modo visual
# --------------------------------------------------------------------------- #
def convert_visual(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="conversor-") as tmp:
        pdf = Path(tmp) / (src.stem + ".pdf")
        progress(None, f"Gerando PDF intermediário ({options.engine.label})…")
        office_to_pdf(src, pdf, options)

        doc = Document()
        section = doc.sections[0]
        pages = list(render_pages(pdf, options.image_dpi, progress))
        if not pages:
            raise ConversionError("A apresentação não tem slides.")

        _, pw, ph = pages[0]
        if pw > ph:  # slides deitados => página em paisagem
            section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width, section.page_height = section.page_height, section.page_width
        for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, side, Cm(1.27))
        usable_w = section.page_width - section.left_margin - section.right_margin
        usable_h = section.page_height - section.top_margin - section.bottom_margin

        for i, (png, w, h) in enumerate(pages):
            # Proporção da imagem limitada pela largura e pela altura úteis
            ratio = min(usable_w / w, (usable_h * 0.97) / h)
            para = doc.add_paragraph() if i == 0 else doc.paragraphs[-1]
            run = para.add_run()
            if i > 0:
                run.add_break(WD_BREAK.PAGE)
            run.add_picture(io.BytesIO(png), width=Emu(int(w * ratio)))

        progress(1.0, "Salvando documento…")
        doc.save(str(dst))
    return []


# --------------------------------------------------------------------------- #
# Modo estrutural
# --------------------------------------------------------------------------- #
def _sorted_shapes(shapes):
    def key(shape):
        return (shape.top or 0, shape.left or 0)

    for shape in sorted(shapes, key=key):
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _sorted_shapes(shape.shapes)
        else:
            yield shape


def _placeholder_type(shape):
    if not shape.is_placeholder:
        return None
    try:
        return shape.placeholder_format.type
    except ValueError:
        return None


def _bullet_style(doc, level: int) -> str:
    name = "List Bullet" if level == 0 else f"List Bullet {min(level + 1, 3)}"
    return name if name in doc.styles else "List Bullet"


def _add_text_frame(doc, text_frame, as_bullets: bool) -> None:
    for para in text_frame.paragraphs:
        text = "".join(r.text for r in para.runs).strip()
        if not text:
            continue
        if as_bullets or para.level > 0:
            out = doc.add_paragraph(style=_bullet_style(doc, para.level))
        else:
            out = doc.add_paragraph()
        for run in para.runs:
            if not run.text:
                continue
            new = out.add_run(run.text)
            new.bold = run.font.bold
            new.italic = run.font.italic
            new.underline = run.font.underline


def _add_table(doc, table) -> None:
    rows, cols = len(table.rows), len(table.columns)
    out = doc.add_table(rows=rows, cols=cols)
    out.style = "Table Grid"
    for r in range(rows):
        for c in range(cols):
            out.cell(r, c).text = table.cell(r, c).text
    doc.add_paragraph()


def _add_picture(doc, shape, max_width) -> bool:
    try:
        blob = shape.image.blob
        width = min(shape.width or max_width, max_width)
        doc.add_picture(io.BytesIO(blob), width=Emu(width))
        return True
    except Exception:
        return False  # formatos como EMF/WMF nem sempre são aceitos


def _normalize(text: str) -> str:
    return " ".join(text.split()).lower()


def _repeated_texts(prs) -> set[str]:
    """Textos que aparecem em boa parte dos slides (rodapés, endereço, logo em texto).

    Muitas apresentações colocam o rodapé como caixa de texto comum em cada
    slide, e não no slide mestre. No Word isso viraria ruído repetido.
    """
    slides = list(prs.slides)
    if len(slides) < 3:
        return set()
    counts: dict[str, int] = {}
    for slide in slides:
        seen = {
            _normalize(shape.text_frame.text)
            for shape in _sorted_shapes(slide.shapes)
            if shape.has_text_frame and shape.text_frame.text.strip()
        }
        for text in seen:
            counts[text] = counts.get(text, 0) + 1
    limit = max(3, len(slides) // 2)
    return {text for text, n in counts.items() if n >= limit}


def _is_page_number(text: str) -> bool:
    return text.strip().isdigit() and len(text.strip()) <= 3


def _first_short_text(slide, repeated: set[str]):
    """Slides sem placeholder de título: o primeiro texto curto do topo vira o título."""
    for shape in _sorted_shapes(slide.shapes):
        if not shape.has_text_frame or _placeholder_type(shape) in SKIP_TYPES:
            continue
        text = shape.text_frame.text.strip()
        if not text or _normalize(text) in repeated or _is_page_number(text):
            continue
        short = len(text) <= 90 and text.count("\n") <= 2
        return shape if short else None
    return None


def convert_structural(
    src: Path, dst: Path, options: ConversionOptions, progress: Progress
) -> list[str]:
    try:
        prs = Presentation(str(src))
    except Exception as exc:
        raise ConversionError(f"Não foi possível abrir a apresentação: {exc}") from exc

    doc = Document()
    section = doc.sections[0]
    max_width = section.page_width - section.left_margin - section.right_margin
    warnings: list[str] = []
    skipped = {"chart": 0, "picture": 0}

    total = len(prs.slides)
    if total == 0:
        raise ConversionError("A apresentação não tem slides.")
    repeated = _repeated_texts(prs)

    for index, slide in enumerate(prs.slides, start=1):
        progress((index - 1) / total, f"Lendo slide {index} de {total}")
        title_shape = next(
            (s for s in slide.shapes if _placeholder_type(s) in TITLE_TYPES and s.has_text_frame),
            None,
        )
        if title_shape is None:
            title_shape = _first_short_text(slide, repeated)
        title = " ".join(title_shape.text_frame.text.split()) if title_shape is not None else ""
        doc.add_heading(title or f"Slide {index}", level=1)

        for shape in _sorted_shapes(slide.shapes):
            # O python-pptx cria um objeto novo a cada acesso: comparar pelo id
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            ph_type = _placeholder_type(shape)
            if ph_type in SKIP_TYPES:
                continue
            if shape.has_text_frame and shape.text_frame.text.strip():
                text = shape.text_frame.text
                if _normalize(text) in repeated or _is_page_number(text):
                    continue
                as_bullets = ph_type in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT)
                _add_text_frame(doc, shape.text_frame, as_bullets)
            elif getattr(shape, "has_table", False) and shape.has_table:
                _add_table(doc, shape.table)
            elif getattr(shape, "has_chart", False) and shape.has_chart:
                skipped["chart"] += 1
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE or hasattr(shape, "image"):
                if not _add_picture(doc, shape, max_width):
                    skipped["picture"] += 1

        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                para = doc.add_paragraph()
                label = para.add_run("Notas do apresentador: ")
                label.bold = True
                para.add_run(notes).italic = True

    if skipped["chart"]:
        warnings.append(
            f"{skipped['chart']} gráfico(s) não foram convertidos no modo Estrutural; "
            "use o modo Visual para mantê-los."
        )
    if skipped["picture"]:
        warnings.append(f"{skipped['picture']} imagem(ns) em formato não suportado foram ignoradas.")

    progress(1.0, "Salvando documento…")
    doc.save(str(dst))
    return warnings
