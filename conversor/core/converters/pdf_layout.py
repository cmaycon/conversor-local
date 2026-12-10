"""Leitura do layout de uma página de PDF para recriá-la "fiel e editável".

A página vira duas camadas:
- um fundo (imagem da página sem o texto): formas, cores, ícones e fotos;
- caixas de texto na posição exata, com fonte, tamanho, cor, negrito e itálico.

Os conversores PDF -> PowerPoint e PDF -> Word (modo fiel) montam o arquivo
final a partir dessa representação neutra.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache

import pymupdf

from . import ocr
from .common import clean_symbol_text

_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
_STYLE_SUFFIX = re.compile(
    r"[-,](Bold|Italic|Oblique|Regular|Roman|BoldItalic|BoldOblique|MT|PS|PSMT)+$", re.I
)

# flags de span do MuPDF
_FLAG_ITALIC = 2
_FLAG_SERIF = 4
_FLAG_MONO = 8
_FLAG_BOLD = 16

_SERIF_HINTS = ("serif", "slab", "times", "roman", "garamond", "georgia", "cambria", "book")
_FALLBACK_SANS = "Arial"
_FALLBACK_SERIF = "Cambria"     # o LibreOffice traz a Caladea, com as mesmas medidas
_FALLBACK_MONO = "Courier New"


@dataclass
class TextRun:
    text: str
    font: str
    size: float  # pt
    bold: bool
    italic: bool
    color: tuple[int, int, int]
    bbox: tuple[float, float, float, float] | None = None  # só no OCR: onde a palavra está na imagem


@dataclass
class TextLine:
    runs: list[TextRun]
    pitch: float  # distância até a linha seguinte (pt): vira espaçamento exato
    bbox: tuple[float, float, float, float] = (0, 0, 0, 0)


@dataclass
class TextBox:
    x: float
    y: float
    width: float
    height: float
    lines: list[TextLine] = field(default_factory=list)


@dataclass
class PageLayout:
    width: float
    height: float
    boxes: list[TextBox]
    raw_blocks: list[dict]  # usado para apagar o texto do fundo
    substituted: set[str] = field(default_factory=set)  # fontes que não estão instaladas
    ocr: bool = False  # texto lido por OCR (página escaneada)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@lru_cache(maxsize=1)
def installed_fonts() -> frozenset[str]:
    """Famílias de fonte instaladas no Windows (todas as do sistema e as do usuário)."""
    if sys.platform != "win32":
        return frozenset()
    import winreg

    names: set[str] = set()
    path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, path) as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    entry = re.sub(r"\s*\(.*?\)\s*$", "", winreg.EnumValue(key, i)[0])
                    for part in entry.split("&"):
                        part = part.strip()
                        names.add(_key(part))
                        # "Arial Bold Italic" também conta como "Arial"
                        names.add(_key(re.sub(r"\s+(Bold|Italic|Light|Black|Semibold|"
                                              r"Medium|Thin|Regular|Oblique)(\s.*)?$", "", part, flags=re.I)))
        except OSError:
            continue
    return frozenset(names)


def resolve_font(name: str, flags: int = 0) -> tuple[str, bool]:
    """Fonte que será escrita no arquivo e se ela foi trocada por uma parecida."""
    fonts = installed_fonts()
    if not fonts or _key(name) in fonts:
        return name, False
    lower = name.lower()
    if flags & _FLAG_MONO or "mono" in lower or "courier" in lower:
        return _FALLBACK_MONO, True
    if flags & _FLAG_SERIF or any(h in lower for h in _SERIF_HINTS):
        return _FALLBACK_SERIF, True
    return _FALLBACK_SANS, True


def font_name(raw: str) -> str:
    name = _SUBSET_PREFIX.sub("", raw)
    name = _STYLE_SUFFIX.sub("", name)
    name = re.sub(r"(MT|PS|PSMT)$", "", name)
    # "TimesNewRoman" -> "Times New Roman"
    if " " not in name:
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    # "Arial-Black" -> "Arial Black"
    name = name.replace("-", " ").replace("_", " ")
    return re.sub(r"\s+", " ", name).strip() or "Arial"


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


def _line_text(line: dict) -> str:
    return "".join(s["text"] for s in line["spans"])


def _group_lines(page: pymupdf.Page, textpage=None) -> list[list[dict]]:
    """Grupos de linhas horizontais empilhadas e alinhadas.

    O MuPDF às vezes junta num mesmo bloco linhas lado a lado (células de
    tabela, marcador + texto da lista). Só mantemos juntas as linhas
    empilhadas e alinhadas; o resto vira caixas separadas na posição exata.
    """
    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT, textpage=textpage)
    groups: list[list[dict]] = []
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        current: list[dict] = []
        for line in block["lines"]:
            if not _is_horizontal(line) or not _line_text(line).strip():
                continue
            if textpage is not None and ocr.is_noise(_line_text(line)):
                continue
            if current and _continues(current, line):
                current.append(line)
            else:
                if current:
                    groups.append(current)
                current = [line]
        if current:
            groups.append(current)
    return groups


def _pitch(lines: list[dict], i: int) -> float:
    size = _line_size(lines[i])
    if i + 1 < len(lines):
        pitch = lines[i + 1]["spans"][0]["origin"][1] - lines[i]["spans"][0]["origin"][1]
    elif i > 0:
        pitch = lines[i]["spans"][0]["origin"][1] - lines[i - 1]["spans"][0]["origin"][1]
    else:
        pitch = size * 1.2
    if pitch <= 0 or pitch > size * 3:
        pitch = size * 1.2
    return pitch


def _runs(line: dict, substituted: set[str], from_ocr: bool = False) -> list[TextRun]:
    runs = []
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
        color = span.get("color", 0)
        raw = span["font"].lower()
        if from_ocr:
            # O OCR não sabe a fonte; a cor vem depois, medida na imagem
            resolved, raw = "Arial", ""
            text = ocr.clean_word(text)
        else:
            font = font_override or font_name(span["font"])
            resolved, swapped = resolve_font(font, span["flags"])
            if swapped:
                substituted.add(font)
        runs.append(TextRun(
            text=text,
            font=resolved,
            size=max(span["size"], 1.0),
            bold=bool(span["flags"] & _FLAG_BOLD) or "bold" in raw,
            italic=bool(span["flags"] & _FLAG_ITALIC) or "italic" in raw,
            color=((color >> 16) & 255, (color >> 8) & 255, color & 255),
            bbox=tuple(span["bbox"]) if from_ocr else None,
        ))
    return runs


def read_page(page: pymupdf.Page, use_ocr: bool = False) -> PageLayout:
    """Layout da página. Com ``use_ocr``, páginas escaneadas são lidas por OCR."""
    from_ocr = use_ocr and ocr.is_available() and ocr.page_needs_ocr(page)
    groups = _group_lines(page, ocr.textpage(page) if from_ocr else None)
    substituted: set[str] = set()
    boxes = []
    for lines in groups:
        x0 = min(ln["bbox"][0] for ln in lines)
        y0 = min(ln["bbox"][1] for ln in lines)
        x1 = max(ln["bbox"][2] for ln in lines)
        y1 = max(ln["bbox"][3] for ln in lines)
        box = TextBox(x0, y0, max(x1 - x0, 1), max(y1 - y0, 1))
        for i, line in enumerate(lines):
            runs = _runs(line, substituted, from_ocr)
            if runs:
                box.lines.append(TextLine(runs, _pitch(lines, i), tuple(line["bbox"])))
        if box.lines:
            boxes.append(box)
    blocks = [{"lines": lines} for lines in groups]
    return PageLayout(page.rect.width, page.rect.height, boxes, blocks, substituted, from_ocr)


def font_warning(substituted: set[str]) -> list[str]:
    if not substituted:
        return []
    names = ", ".join(sorted(substituted))
    return [
        f"Fontes que não estão instaladas neste computador foram trocadas por "
        f"parecidas: {names}. Instale-as para ficar idêntico ao original."
    ]


def background_png(doc: pymupdf.Document, index: int, layout: PageLayout | None, dpi: int) -> bytes:
    """Imagem da página; se houver layout, sem o texto que será recriado por cima."""
    if not layout or not layout.boxes:
        return doc[index].get_pixmap(dpi=dpi).tobytes("png")
    if layout.ocr:
        # O texto escaneado faz parte da imagem: é apagado nos pixels
        png = doc[index].get_pixmap(dpi=dpi).tobytes("png")
        return ocr.refine_and_erase(png, layout, dpi / 72)
    tmp = pymupdf.open()
    try:
        tmp.insert_pdf(doc, from_page=index, to_page=index)
        page = tmp[0]
        for block in layout.raw_blocks:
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
