"""PDF -> PowerPoint.

Cada página vira um slide. Com ``editable_text`` ligado, o texto da página é
removido da imagem de fundo e recriado por cima como caixas de texto
editáveis, na mesma posição, tamanho e cor. Com ele desligado, o slide é só a
imagem da página.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Emu, Pt

from ..formats import ConversionOptions
from .common import Progress, clean_symbol_text, open_pdf, scanned_warning

EMU_PER_PT = 12700
MAX_SLIDE_PT = 56 * 72  # limite do PowerPoint: 56 polegadas

_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
_STYLE_SUFFIX = re.compile(
    r"[-,](Bold|Italic|Oblique|Regular|Roman|BoldItalic|BoldOblique|MT|PS|PSMT)+$", re.I
)

# flags de span do MuPDF
_FLAG_ITALIC = 2
_FLAG_BOLD = 16


def _font_name(raw: str) -> str:
    name = _SUBSET_PREFIX.sub("", raw)
    name = _STYLE_SUFFIX.sub("", name)
    name = re.sub(r"(MT|PS|PSMT)$", "", name)
    # "TimesNewRoman" -> "Times New Roman"
    if " " not in name:
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    return name.strip() or "Arial"


def _is_horizontal(line: dict) -> bool:
    dx, dy = line.get("dir", (1, 0))
    return abs(dy) < 1e-3 and dx > 0


def _line_size(line: dict) -> float:
    return max(s["size"] for s in line["spans"])


def _continues(group: list[dict], line: dict) -> bool:
    """A linha é a continuação do parágrafo (logo abaixo e alinhada à esquerda)?"""
    prev = group[-1]
    size = max(_line_size(prev), _line_size(line))
    same_left = abs(line["bbox"][0] - group[0]["bbox"][0]) <= size * 0.6
    below = line["bbox"][1] >= prev["bbox"][1] + size * 0.5
    close = line["bbox"][1] - prev["bbox"][3] <= size * 1.2
    return same_left and below and close


def _text_lines(page: pymupdf.Page) -> list[dict]:
    """Grupos de linhas horizontais que viram caixas de texto editáveis.

    O MuPDF às vezes junta num mesmo bloco linhas lado a lado (células de
    tabela, marcador + texto da lista). Só mantemos juntas as linhas
    empilhadas e alinhadas; o resto vira caixas separadas na posição exata.
    """
    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
    groups: list[list[dict]] = []
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        current: list[dict] = []
        for line in block["lines"]:
            if not _is_horizontal(line) or not any(s["text"].strip() for s in line["spans"]):
                continue
            if current and _continues(current, line):
                current.append(line)
            else:
                if current:
                    groups.append(current)
                current = [line]
        if current:
            groups.append(current)

    blocks = []
    for lines in groups:
        x0 = min(ln["bbox"][0] for ln in lines)
        y0 = min(ln["bbox"][1] for ln in lines)
        x1 = max(ln["bbox"][2] for ln in lines)
        y1 = max(ln["bbox"][3] for ln in lines)
        blocks.append({"bbox": (x0, y0, x1, y1), "lines": lines})
    return blocks




def _background_png(doc: pymupdf.Document, index: int, blocks: list[dict], dpi: int) -> bytes:
    """Imagem da página sem o texto que será recriado."""
    tmp = pymupdf.open()
    try:
        tmp.insert_pdf(doc, from_page=index, to_page=index)
        page = tmp[0]
        for block in blocks:
            for line in block["lines"]:
                for span in line["spans"]:
                    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=False)
        page.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_NONE,
            graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        )
        return page.get_pixmap(dpi=dpi).tobytes("png")
    finally:
        tmp.close()


def _add_text_block(slide, block: dict, scale: float, off_x: float, off_y: float) -> None:
    x0, y0, x1, y1 = block["bbox"]
    lines = block["lines"]
    width = max(x1 - x0, 1) * 1.05  # folga para fontes substitutas mais largas
    height = max(y1 - y0, 1)

    box = slide.shapes.add_textbox(
        Emu(int((off_x + x0 * scale) * EMU_PER_PT)),
        Emu(int((off_y + y0 * scale) * EMU_PER_PT)),
        Emu(int(width * scale * EMU_PER_PT)),
        Emu(int(height * scale * EMU_PER_PT)),
    )
    tf = box.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    for i, line in enumerate(lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        size = max(s["size"] for s in line["spans"])
        # Distância real entre as linhas no PDF => espaçamento exato no slide
        if i + 1 < len(lines):
            pitch = lines[i + 1]["spans"][0]["origin"][1] - line["spans"][0]["origin"][1]
        elif i > 0:
            pitch = line["spans"][0]["origin"][1] - lines[i - 1]["spans"][0]["origin"][1]
        else:
            pitch = size * 1.2
        if pitch <= 0 or pitch > size * 3:
            pitch = size * 1.2
        para.line_spacing = Pt(pitch * scale)
        para.space_before = para.space_after = Pt(0)

        prev_x1 = None
        for span in line["spans"]:
            text, font_override = clean_symbol_text(span["text"], span["font"])
            if not text:
                continue
            # Espaços que o PDF representa só como distância entre spans
            if prev_x1 is not None and span["bbox"][0] - prev_x1 > span["size"] * 0.25:
                if not text.startswith(" "):
                    text = " " + text
            prev_x1 = span["bbox"][2]

            run = para.add_run()
            run.text = text
            font = run.font
            font.size = Pt(max(span["size"] * scale, 1))
            font.name = font_override or _font_name(span["font"])
            font.bold = bool(span["flags"] & _FLAG_BOLD) or "bold" in span["font"].lower()
            font.italic = bool(span["flags"] & _FLAG_ITALIC) or "italic" in span["font"].lower()
            color = span.get("color", 0)
            font.color.rgb = RGBColor((color >> 16) & 255, (color >> 8) & 255, color & 255)


def convert(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    doc = open_pdf(src)
    try:
        warnings = scanned_warning(doc)

        # O PowerPoint tem um único tamanho de slide: usamos o da 1ª página.
        first = doc[0].rect
        fit = min(1.0, MAX_SLIDE_PT / max(first.width, first.height))
        slide_w, slide_h = first.width * fit, first.height * fit

        prs = Presentation()
        prs.slide_width = Emu(int(slide_w * EMU_PER_PT))
        prs.slide_height = Emu(int(slide_h * EMU_PER_PT))
        blank = prs.slide_layouts[6]

        total = doc.page_count
        for i, page in enumerate(doc):
            progress(i / total, f"Montando slide {i + 1} de {total}")
            rect = page.rect
            scale = min(slide_w / rect.width, slide_h / rect.height)
            off_x = (slide_w - rect.width * scale) / 2
            off_y = (slide_h - rect.height * scale) / 2

            blocks = _text_lines(page) if options.editable_text else []
            if blocks:
                png = _background_png(doc, i, blocks, options.image_dpi)
            else:
                png = page.get_pixmap(dpi=options.image_dpi).tobytes("png")

            slide = prs.slides.add_slide(blank)
            slide.shapes.add_picture(
                io.BytesIO(png),
                Emu(int(off_x * EMU_PER_PT)),
                Emu(int(off_y * EMU_PER_PT)),
                Emu(int(rect.width * scale * EMU_PER_PT)),
                Emu(int(rect.height * scale * EMU_PER_PT)),
            )
            for block in blocks:
                _add_text_block(slide, block, scale, off_x, off_y)

        if any(abs(p.rect.width / p.rect.height - first.width / first.height) > 0.01 for p in doc):
            warnings.append(
                "O PDF tem páginas de tamanhos diferentes; elas foram ajustadas ao "
                "tamanho do primeiro slide."
            )
    finally:
        doc.close()

    progress(1.0, "Salvando apresentação…")
    prs.save(str(dst))
    return warnings
