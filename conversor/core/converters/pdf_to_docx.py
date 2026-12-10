"""PDF -> Word usando a biblioteca pdf2docx."""

from __future__ import annotations

import logging
import re
import warnings as py_warnings
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from ..formats import ConversionError, ConversionOptions
from .common import Progress, clean_symbol_text, open_pdf, scanned_warning

_PAGE_LOG = re.compile(r"\((\d+)/(\d+)\) Page")


class _ProgressHandler(logging.Handler):
    """Transforma o log do pdf2docx ('[3/4] Parsing pages', '(2/10) Page 1') em progresso."""

    def __init__(self, progress: Progress) -> None:
        super().__init__(logging.INFO)
        self.progress = progress
        self.stage = "parse"

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if "Creating pages" in msg:
            self.stage = "create"
            return
        match = _PAGE_LOG.search(msg)
        if not match:
            return
        done, total = int(match.group(1)), int(match.group(2))
        if self.stage == "parse":
            self.progress(0.7 * done / total, f"Analisando página {done} de {total}")
        else:
            self.progress(0.7 + 0.25 * done / total, f"Montando página {done} de {total}")


def _fix_symbol_bullets(path: Path) -> None:
    """Troca marcadores da fonte Symbol (que viram quadrados) por caracteres normais."""
    doc = Document(str(path))

    def paragraphs():
        yield from doc.paragraphs
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    yield from cell.paragraphs

    changed = False
    for para in paragraphs():
        for run in para.runs:
            fixed, font = clean_symbol_text(run.text, run.font.name or "")
            if font and (fixed != run.text or font != run.font.name):
                run.text = fixed
                run.font.name = font
                rfonts = run._r.get_or_add_rPr().get_or_add_rFonts()
                for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                    rfonts.set(qn(attr), font)
                changed = True
    if changed:
        doc.save(str(path))


def convert(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    with py_warnings.catch_warnings():
        py_warnings.simplefilter("ignore", FutureWarning)  # pdf2docx usa "import fitz"
        from pdf2docx import Converter

    doc = open_pdf(src)
    try:
        warnings = scanned_warning(doc)
        pages = doc.page_count
    finally:
        doc.close()

    progress(None, f"Abrindo PDF com {pages} página(s)…")
    root = logging.getLogger()
    handler = _ProgressHandler(progress)
    old_level = root.level
    old_handlers = root.handlers[:]
    root.handlers = [handler]  # sem saída no console, só progresso
    root.setLevel(logging.INFO)
    cv = Converter(str(src))
    try:
        cv.convert(str(dst), multi_processing=False)
    except Exception as exc:
        raise ConversionError(f"Falha ao converter o PDF para Word: {exc}") from exc
    finally:
        cv.close()
        root.handlers = old_handlers
        root.setLevel(old_level)

    progress(0.97, "Ajustando marcadores…")
    _fix_symbol_bullets(dst)
    return warnings
