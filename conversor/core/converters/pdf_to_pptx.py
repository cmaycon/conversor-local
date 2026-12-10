"""PDF -> PowerPoint.

Cada página vira um slide. Com ``editable_text`` ligado, o texto da página é
removido da imagem de fundo e recriado por cima como caixas de texto
editáveis, na mesma posição, tamanho e cor. Com ele desligado, o slide é só a
imagem da página.
"""

from __future__ import annotations

import io
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Emu, Pt

from ..formats import ConversionOptions
from . import ocr
from .common import Progress, open_pdf, scanned_warning
from .pdf_layout import TextBox, background_png, font_warning, read_page

EMU_PER_PT = 12700
MAX_SLIDE_PT = 56 * 72  # limite do PowerPoint: 56 polegadas
WIDTH_SLACK = 1.05      # folga para fontes substitutas um pouco mais largas


def _emu(pt: float) -> Emu:
    return Emu(int(pt * EMU_PER_PT))


def _add_text_box(slide, box: TextBox, scale: float, off_x: float, off_y: float) -> None:
    shape = slide.shapes.add_textbox(
        _emu(off_x + box.x * scale),
        _emu(off_y + box.y * scale),
        _emu(box.width * WIDTH_SLACK * scale),
        _emu(box.height * scale),
    )
    tf = shape.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    for i, line in enumerate(box.lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.line_spacing = Pt(line.pitch * scale)  # distância real entre as linhas no PDF
        para.space_before = para.space_after = Pt(0)
        for item in line.runs:
            run = para.add_run()
            run.text = item.text
            font = run.font
            font.size = Pt(max(item.size * scale, 1))
            font.name = item.font
            font.bold = item.bold
            font.italic = item.italic
            font.color.rgb = RGBColor(*item.color)


def convert(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    doc = open_pdf(src)
    try:
        substituted: set[str] = set()
        use_ocr = options.editable_text and options.ocr and ocr.is_available()
        ocr_pages = 0
        warnings = scanned_warning(doc, ocr_ready=use_ocr)

        # O PowerPoint tem um único tamanho de slide: usamos o da 1ª página.
        first = doc[0].rect
        fit = min(1.0, MAX_SLIDE_PT / max(first.width, first.height))
        slide_w, slide_h = first.width * fit, first.height * fit

        prs = Presentation()
        prs.slide_width = _emu(slide_w)
        prs.slide_height = _emu(slide_h)
        blank = prs.slide_layouts[6]

        total = doc.page_count
        for i, page in enumerate(doc):
            if use_ocr and ocr.page_needs_ocr(page):
                progress(i / total, f"Lendo o texto da página {i + 1} de {total} (OCR)…")
            else:
                progress(i / total, f"Montando slide {i + 1} de {total}")
            rect = page.rect
            scale = min(slide_w / rect.width, slide_h / rect.height)
            off_x = (slide_w - rect.width * scale) / 2
            off_y = (slide_h - rect.height * scale) / 2

            layout = read_page(page, use_ocr) if options.editable_text else None
            if layout:
                substituted |= layout.substituted
                ocr_pages += layout.ocr
            png = background_png(doc, i, layout, options.image_dpi)

            slide = prs.slides.add_slide(blank)
            slide.shapes.add_picture(
                io.BytesIO(png), _emu(off_x), _emu(off_y),
                _emu(rect.width * scale), _emu(rect.height * scale),
            )
            for box in layout.boxes if layout else []:
                _add_text_box(slide, box, scale, off_x, off_y)

        if any(abs(p.rect.width / p.rect.height - first.width / first.height) > 0.01 for p in doc):
            warnings.append(
                "O PDF tem páginas de tamanhos diferentes; elas foram ajustadas ao "
                "tamanho do primeiro slide."
            )
        warnings += font_warning(substituted) + ocr.warning(ocr_pages)
    finally:
        doc.close()

    progress(1.0, "Salvando apresentação…")
    prs.save(str(dst))
    return warnings
