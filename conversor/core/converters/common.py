"""Utilidades compartilhadas pelos conversores."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterator, Optional

import pymupdf

from ..formats import ConversionError

# progress(fração 0..1 ou None para "indeterminado", mensagem)
Progress = Callable[[Optional[float], str], None]


def no_progress(_fraction: Optional[float], _message: str) -> None:
    pass


# Marcadores das fontes Symbol/Wingdings ficam na área de uso privado do
# Unicode e aparecem como quadrados quando exibidos em outras fontes.
_SYMBOL_MAP = str.maketrans({
    "": "•", "": "▪", "": "➢", "": "❖", "": "✓",
    "": "■", "": "◆", "": "→", "": "•", "": "–",
    "": "o",
})


def _is_private_use(ch: str) -> bool:
    return "" <= ch <= ""


def clean_symbol_text(text: str, font: str) -> tuple[str, str | None]:
    """Texto legível e, se era marcador de fonte simbólica, a fonte substituta."""
    if any(_is_private_use(ch) for ch in text):
        translated = text.translate(_SYMBOL_MAP)
        return "".join(ch for ch in translated if not _is_private_use(ch)), "Arial"
    if "symbol" in font.lower() or "wingding" in font.lower():
        return text, "Arial"
    return text, None


def open_pdf(path: Path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise ConversionError(
            "Não foi possível abrir o PDF. O arquivo pode estar corrompido ou não ser um PDF válido."
        ) from exc
    if doc.needs_pass:
        doc.close()
        raise ConversionError("O PDF está protegido por senha.")
    if doc.page_count == 0:
        doc.close()
        raise ConversionError("O PDF não tem páginas.")
    return doc


def text_coverage(doc: pymupdf.Document) -> float:
    """Fração das páginas que têm texto extraível (0 = parece escaneado)."""
    with_text = sum(1 for page in doc if page.get_text("text").strip())
    return with_text / doc.page_count


def scanned_warning(doc: pymupdf.Document, ocr_ready: bool = False) -> list[str]:
    """Aviso para PDFs escaneados. Com o OCR pronto, o aviso vem do próprio OCR."""
    if ocr_ready:
        return []
    coverage = text_coverage(doc)
    if coverage == 0:
        return [
            "O PDF parece ser escaneado (só imagens, sem texto). O resultado terá "
            "as páginas como imagem. Para ler o texto, instale o OCR "
            "(scripts\\setup_ocr.ps1) e deixe-o ligado em Configurações."
        ]
    if coverage < 0.5:
        return ["Várias páginas do PDF parecem escaneadas; o texto delas não ficará editável."]
    return []


def render_pages(
    pdf_path: Path, dpi: int, progress: Progress = no_progress
) -> Iterator[tuple[bytes, float, float]]:
    """Gera (png, largura_pt, altura_pt) para cada página."""
    doc = open_pdf(pdf_path)
    try:
        total = doc.page_count
        for i, page in enumerate(doc):
            progress(i / total, f"Renderizando página {i + 1} de {total}")
            pix = page.get_pixmap(dpi=dpi)
            yield pix.tobytes("png"), page.rect.width, page.rect.height
    finally:
        doc.close()
