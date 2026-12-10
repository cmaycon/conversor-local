"""OCR: leitura do texto de páginas escaneadas.

Usa o Tesseract que já vem dentro do PyMuPDF; só os arquivos de idioma ficam
em vendor/tessdata (scripts/setup_ocr.ps1). Tudo roda no computador.
"""

from __future__ import annotations

import io
import statistics
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from ...paths import vendor_dir

OCR_DPI = 300           # resolução usada para ler o texto
_TEXT_DISTANCE = 90     # quão diferente do fundo um pixel precisa ser para contar como letra


def tessdata_dir() -> Path | None:
    folder = vendor_dir() / "tessdata"
    return folder if (folder / "por.traineddata").is_file() else None


def is_available() -> bool:
    return tessdata_dir() is not None


def languages() -> str:
    folder = tessdata_dir()
    langs = ["por"] + (["eng"] if folder and (folder / "eng.traineddata").is_file() else [])
    return "+".join(langs)


def page_needs_ocr(page: pymupdf.Page) -> bool:
    """Página sem texto, mas com imagem: cara de página escaneada."""
    return not page.get_text("text").strip() and bool(page.get_images(full=False))


def textpage(page: pymupdf.Page) -> pymupdf.TextPage:
    return page.get_textpage_ocr(
        flags=pymupdf.TEXTFLAGS_TEXT,
        language=languages(),
        dpi=OCR_DPI,
        full=True,
        tessdata=str(tessdata_dir()),
    )


def clean_word(text: str) -> str:
    """Tira restos de bordas de tabela grudados na palavra ("[vendas", "Meta|")."""
    core = text.strip()
    stripped = core.lstrip("[|").rstrip("]|")
    return text.replace(core, stripped) if stripped else text


def is_noise(text: str) -> bool:
    """Restos que o OCR "lê" em bordas, marcadores e sujeira da digitalização.

    Linhas assim não viram texto: ficam só na imagem de fundo, onde parecem
    o que são (um marcador, uma borda de tabela).
    """
    clean = text.strip()
    alnum = [c for c in clean if c.isalnum()]
    if not alnum:
        return True
    return len(clean) == 1 and not clean.isdigit()


# --------------------------------------------------------------------------- #
# Fundo sem o texto escaneado
# --------------------------------------------------------------------------- #
def _distance(a, b) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def _ring(img, x0: int, y0: int, x1: int, y1: int, pad: int = 3) -> list[tuple[int, int, int]]:
    w, h = img.size
    pixels = []
    for x in range(max(x0 - pad, 0), min(x1 + pad, w), 2):
        for y in (max(y0 - pad, 0), min(y1 + pad, h - 1)):
            pixels.append(img.getpixel((x, y)))
    for y in range(max(y0 - pad, 0), min(y1 + pad, h), 2):
        for x in (max(x0 - pad, 0), min(x1 + pad, w - 1)):
            pixels.append(img.getpixel((x, y)))
    return pixels


def _pixels(img) -> list[tuple[int, int, int]]:
    raw = img.tobytes()  # RGB, linha a linha
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


def _median(pixels) -> tuple[int, int, int]:
    return tuple(int(statistics.median(p[i] for p in pixels)) for i in range(3))


# Proporção entre a altura da tinta de uma palavra e o tamanho da fonte
# (medidas típicas de fontes como Arial): depende das letras que ela tem.
_ASCENDERS = set("bdfhiklt0123456789/()[]{}!?%&#@$|")
_DESCENDERS = set("gjpqyç,;()[]{}|")


def _ink_ratio(text: str) -> float:
    letters = text.strip()
    accented_cap = any(c.isupper() and unicodedata.decomposition(c) for c in letters)
    high = accented_cap or any(c.isupper() or c in _ASCENDERS or unicodedata.decomposition(c) for c in letters)
    low = any(c in _DESCENDERS or c == "Ç" for c in letters)
    if accented_cap:
        return 1.1 if low else 0.93
    if high and low:
        return 0.93
    if high or low:
        return 0.72
    return 0.52  # só letras como a, c, e, m, o, s


@dataclass
class _Measure:
    size: float
    color: tuple[int, int, int] | None
    background: tuple[int, int, int]
    top: float | None = None  # topo da tinta (pt), para reposicionar a caixa


def _main_band(rows: dict[int, int], gap: int = 2) -> tuple[int, int]:
    """Altura (px) da faixa de linhas com mais tinta.

    Às vezes o OCR junta duas linhas de texto (ou texto e ícone) numa só; cada
    linha real é uma faixa de tinta separada por linhas em branco. Acentos,
    separados da letra por 1 ou 2 pixels, continuam na mesma faixa.
    """
    bands: list[list[int]] = []
    for row in sorted(rows):
        if bands and row - bands[-1][-1] <= gap + 1:
            bands[-1].append(row)
        else:
            bands.append([row])
    # Faixas de 1 ou 2 pixels são bordas e sublinhados, não letras
    letters = [band for band in bands if band[-1] - band[0] >= 2] or bands
    best = max(letters, key=lambda band: sum(rows[r] for r in band))
    return best[0], best[-1] - best[0] + 1  # (primeira linha, altura)


def _measure(img, box_px, text: str, fallback: float, scale: float) -> _Measure | None:
    x0, y0, x1, y1 = box_px
    ring = _ring(img, x0, y0, x1, y1)
    if not ring or x1 <= x0 or y1 <= y0:
        return None
    background = _median(ring)
    crop = img.crop((x0, y0, x1, y1))
    width = x1 - x0
    rows: dict[int, int] = {}
    ink = []
    for i, pixel in enumerate(_pixels(crop)):
        if _distance(pixel, background) > _TEXT_DISTANCE:
            ink.append(pixel)
            rows[i // width] = rows.get(i // width, 0) + 1
    if not ink:
        return _Measure(fallback, None, background)
    first, height = _main_band(rows)
    # A medida corrige o OCR para baixo (linhas juntadas com ícones), mas não
    # aumenta muito: tinta de bordas e linhas vizinhas só faria crescer.
    size = min(height / scale / _ink_ratio(text), fallback * 1.1)
    return _Measure(size, _median(ink), background, (y0 + first) / scale)


def refine_and_erase(png: bytes, layout, scale: float) -> bytes:
    """Acerta o texto lido por OCR medindo a própria imagem e apaga o que será recriado.

    Para cada palavra: tamanho (pela altura da tinta) e cor das letras. Palavras de 1 ou 2 letras muito maiores que o
    resto da linha são ícones que o OCR tentou ler: saem do texto e ficam na
    imagem. Só o texto que volta como caixa editável é apagado do fundo.
    """
    from PIL import Image, ImageDraw

    img = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = img.size

    def px(bbox):
        x0, y0, x1, y1 = (int(round(v * scale)) for v in bbox)
        return max(x0 - 1, 0), max(y0 - 1, 0), min(x1 + 1, w), min(y1 + 1, h)

    measures = {}
    for box in layout.boxes:
        for line in box.lines:
            for run in line.runs:
                if run.bbox:
                    measures[id(run)] = _measure(img, px(run.bbox), run.text, run.size, scale)

    to_erase = []
    for box in layout.boxes:
        for line in box.lines:
            sizes = [measures[id(r)].size for r in line.runs if measures.get(id(r))]
            line_size = statistics.median(sizes) if sizes else 0
            kept = []
            for run in line.runs:
                m = measures.get(id(run))
                if m is None:
                    kept.append(run)
                    continue
                word = run.text.strip()
                if line_size and len(word) <= 2 and not word.isdigit() and m.size > 1.6 * line_size and len(line.runs) > 1:
                    continue  # ícone lido como letra
                # Todas as palavras da linha com o mesmo tamanho (a mediana é
                # imune a uma ou outra medida errada)
                run.size = max(round((line_size or m.size) * 2) / 2, 4.0)
                if m.color:
                    run.color = m.color
                kept.append(run)
                to_erase.append((px(run.bbox), m.background))
            if kept:
                kept[0].text = kept[0].text.lstrip()
                size = max(r.size for r in kept)
                if not size * 0.95 <= line.pitch <= size * 1.8:
                    line.pitch = size * 1.2  # espaçamento calculado com o tamanho errado do OCR
            line.runs = kept
        box.lines = [line for line in box.lines if line.runs]
        # A caixa começa onde começa o texto que sobrou (sem o ícone)
        starts = [r.bbox[0] for line in box.lines for r in line.runs if r.bbox]
        ends = [r.bbox[2] for line in box.lines for r in line.runs if r.bbox]
        if starts:
            box.width = max(ends) - min(starts)
            box.x = min(starts)
        # Linha juntada com um ícone fica mais alta que o texto: a caixa desce
        # até onde a tinta das letras começa.
        if box.lines:
            first = box.lines[0]
            tops = [measures[id(r)].top for r in first.runs if measures.get(id(r)) and measures[id(r)].top]
            size = max(r.size for r in first.runs)
            if tops and first.bbox[3] - first.bbox[1] > 1.6 * size:
                new_y = statistics.median(tops) - 0.25 * size
                box.height = max(box.height - (new_y - box.y), size)
                box.y = new_y
    layout.boxes = [box for box in layout.boxes if box.lines]

    draw = ImageDraw.Draw(img)
    for rect, background in to_erase:
        draw.rectangle(rect, fill=background)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def warning(pages: int) -> list[str]:
    if not pages:
        return []
    plural = "página escaneada teve" if pages == 1 else f"{pages} páginas escaneadas tiveram"
    return [
        f"{'A' if pages == 1 else 'As'} {plural} o texto lido por OCR. "
        "Confira nomes, números e valores, que podem ter pequenos erros de leitura."
    ]
