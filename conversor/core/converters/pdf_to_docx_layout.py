"""PDF -> Word mantendo a aparência ("fiel e editável").

Cada página do PDF vira uma página do Word do mesmo tamanho, com:
- a imagem da página sem o texto, atrás de tudo (formas, cores, ícones, fotos);
- caixas de texto flutuantes na posição exata, com o texto editável.

O python-docx não tem API para objetos flutuantes, então o XML (DrawingML) das
âncoras é montado aqui. É o mesmo formato que o próprio Word grava para
imagens "atrás do texto" e caixas de texto.
"""

from __future__ import annotations

import io
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml import parse_xml
from docx.shared import Emu, Pt

from ..formats import ConversionOptions
from . import ocr
from .common import Progress, open_pdf, scanned_warning
from .pdf_layout import TextBox, TextLine, background_png, font_warning, read_page

EMU_PER_PT = 12700
MAX_PAGE_PT = 22 * 72  # limite do Word: 22 polegadas
WIDTH_SLACK = 1.06     # folga para fontes substitutas um pouco mais largas

NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
)


def _emu(pt: float) -> int:
    return int(round(pt * EMU_PER_PT))


class _Ids:
    """Word exige ids únicos para cada objeto desenhado no documento."""

    def __init__(self) -> None:
        self.value = 0

    def next(self) -> int:
        self.value += 1
        return self.value


def _anchor_open(ids: _Ids, x: float, y: float, w: float, h: float, behind: bool, name: str) -> str:
    n = ids.next()
    return (
        f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{n}" behindDoc="{1 if behind else 0}" locked="{1 if behind else 0}" '
        f'layoutInCell="1" allowOverlap="1">'
        f'<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>{_emu(x)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>{_emu(y)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{_emu(w)}" cy="{_emu(h)}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapNone/>'
        f'<wp:docPr id="{n}" name="{name} {n}"/>'
    )


def _background_xml(ids: _Ids, rid: str, w: float, h: float) -> str:
    return (
        f'<w:r {NS}><w:drawing>'
        + _anchor_open(ids, 0, 0, w, h, behind=True, name="Fundo")
        + '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="fundo.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        '</a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>'
    )


def _paragraph_xml(line: TextLine, scale: float) -> str:
    twips = max(int(round(line.pitch * scale * 20)), 20)
    runs = []
    for run in line.runs:
        half_points = max(int(round(run.size * scale * 2)), 2)
        font = escape(run.font, {'"': "&quot;"})
        color = "%02X%02X%02X" % run.color
        props = (
            f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}" w:eastAsia="{font}"/>'
            + ("<w:b/><w:bCs/>" if run.bold else "")
            + ("<w:i/><w:iCs/>" if run.italic else "")
            + f'<w:color w:val="{color}"/><w:sz w:val="{half_points}"/><w:szCs w:val="{half_points}"/>'
        )
        runs.append(f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(run.text)}</w:t></w:r>')
    return (
        '<w:p><w:pPr>'
        f'<w:spacing w:before="0" w:after="0" w:line="{twips}" w:lineRule="exact"/>'
        '<w:ind w:left="0" w:right="0" w:firstLine="0"/><w:jc w:val="left"/>'
        '</w:pPr>' + "".join(runs) + '</w:p>'
    )


def _text_box_xml(ids: _Ids, box: TextBox, scale: float) -> str:
    x, y = box.x * scale, box.y * scale
    w, h = box.width * WIDTH_SLACK * scale, box.height * scale
    paragraphs = "".join(_paragraph_xml(line, scale) for line in box.lines)
    return (
        f'<w:r {NS}><w:drawing>'
        + _anchor_open(ids, x, y, w, h, behind=False, name="Texto")
        + '<wp:cNvGraphicFramePr/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<wps:wsp><wps:cNvSpPr txBox="1"/>'
        f'<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></wps:spPr>'
        f'<wps:txbx><w:txbxContent>{paragraphs}</w:txbxContent></wps:txbx>'
        '<wps:bodyPr rot="0" vert="horz" wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" '
        'anchor="t" anchorCtr="0"><a:spAutoFit/></wps:bodyPr>'
        '</wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>'
    )


def _setup_section(section, width: float, height: float) -> None:
    section.orientation = WD_ORIENT.LANDSCAPE if width > height else WD_ORIENT.PORTRAIT
    section.page_width = Emu(_emu(width))
    section.page_height = Emu(_emu(height))
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin",
                 "header_distance", "footer_distance", "gutter"):
        setattr(section, side, 0)


def _anchor_paragraph(doc):
    """Parágrafo vazio e minúsculo que segura os objetos flutuantes da página."""
    para = doc.add_paragraph()
    fmt = para.paragraph_format
    fmt.space_before = fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(1)
    return para


def convert(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    pdf = open_pdf(src)
    word = Document()
    ids = _Ids()
    try:
        substituted: set[str] = set()
        use_ocr = options.editable_text and options.ocr and ocr.is_available()
        ocr_pages = 0
        warnings = scanned_warning(pdf, ocr_ready=use_ocr)
        total = pdf.page_count
        for i, page in enumerate(pdf):
            if use_ocr and ocr.page_needs_ocr(page):
                progress(i / total, f"Lendo o texto da página {i + 1} de {total} (OCR)…")
            else:
                progress(i / total, f"Montando página {i + 1} de {total}")
            rect = page.rect
            scale = min(1.0, MAX_PAGE_PT / max(rect.width, rect.height))
            width, height = rect.width * scale, rect.height * scale

            section = word.sections[0] if i == 0 else word.add_section(WD_SECTION.NEW_PAGE)
            _setup_section(section, width, height)

            layout = read_page(page, use_ocr) if options.editable_text else None
            if layout:
                substituted |= layout.substituted
                ocr_pages += layout.ocr
            png = background_png(pdf, i, layout, options.image_dpi)
            rid, _image = word.part.get_or_add_image(io.BytesIO(png))

            # Os objetos ficam presos a um parágrafo da seção desta página e
            # são posicionados em relação à página, não ao texto.
            para = _anchor_paragraph(word)
            para._p.append(parse_xml(_background_xml(ids, rid, width, height)))
            for box in layout.boxes if layout else []:
                para._p.append(parse_xml(_text_box_xml(ids, box, scale)))
        warnings += font_warning(substituted) + ocr.warning(ocr_pages)
    finally:
        pdf.close()

    progress(1.0, "Salvando documento…")
    word.save(str(dst))
    return warnings
