"""PDF -> Word usando a biblioteca pdf2docx."""

from __future__ import annotations

import logging
import re
import warnings as py_warnings
from pathlib import Path

import pymupdf
from docx import Document
from docx.oxml.ns import qn

from ..formats import ConversionError, ConversionOptions
from . import ocr
from .common import Progress, clean_symbol_text, open_pdf, scanned_warning
from .pdf_layout import background_png, read_page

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


def _ocr_copy(doc, dst: Path, progress: Progress) -> int:
    """Cópia do PDF em que as páginas escaneadas viram texto de verdade.

    Cada página escaneada é trocada pelo texto lido (sem a imagem), na mesma
    posição e tamanho; o pdf2docx monta os parágrafos a partir disso. Páginas
    que já têm texto ficam como estão. Devolve quantas páginas passaram por OCR.
    """
    out = pymupdf.open()
    done = 0
    total = doc.page_count
    for i, page in enumerate(doc):
        if not ocr.page_needs_ocr(page):
            out.insert_pdf(doc, from_page=i, to_page=i)
            continue
        progress(0.6 * i / total, f"Lendo o texto da página {i + 1} de {total} (OCR)…")
        layout = read_page(page, use_ocr=True)
        background_png(doc, i, layout, 100)  # mede tamanho e cor das letras na imagem
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        for row in _rows(layout):
            size = max(r.size for _, line in row for r in line.runs)
            x, y = row[0][0], row[0][1].bbox[1] + size * 0.85  # linha de base
            writer = pymupdf.TextWriter(new.rect)
            for j, (_, line) in enumerate(row):
                for k, run in enumerate(line.runs):
                    text = run.text if (j == 0 or k > 0 or run.text.startswith(" ")) else " " + run.text
                    font = _BOLD if run.bold else _REGULAR
                    _, end_point = writer.append((x, y), text, font=font, fontsize=run.size)
                    x = end_point.x
            writer.write_text(new, color=tuple(c / 255 for c in row[0][1].runs[0].color))
        done += 1
    out.save(str(dst))
    out.close()
    return done


def _rows(layout) -> list[list]:
    """Linhas lidas pelo OCR agrupadas por altura na página.

    Em texto justificado o OCR costuma entregar cada palavra como uma linha
    separada; juntas de novo (da esquerda para a direita), viram a frase.
    Devolve listas de (x, linha), de cima para baixo.
    """
    items = sorted(
        ((line.bbox[0], line) for box in layout.boxes for line in box.lines if line.runs),
        key=lambda item: item[1].bbox[3],
    )
    rows: list[list] = []
    for x, line in items:
        size = max(r.size for r in line.runs)
        last = rows[-1] if rows else None
        if last and abs(last[0][1].bbox[3] - line.bbox[3]) <= size * 0.4:
            last.append((x, line))
        else:
            rows.append([(x, line)])
    for row in rows:
        row.sort(key=lambda item: item[0])
    return rows


_REGULAR = pymupdf.Font("helv")
_BOLD = pymupdf.Font("hebo")


def convert(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    with py_warnings.catch_warnings():
        py_warnings.simplefilter("ignore", FutureWarning)  # pdf2docx usa "import fitz"
        from pdf2docx import Converter

    use_ocr = options.ocr and ocr.is_available()
    doc = open_pdf(src)
    ocr_src = None
    try:
        warnings = scanned_warning(doc, ocr_ready=use_ocr)
        pages = doc.page_count
        if use_ocr and any(ocr.page_needs_ocr(page) for page in doc):
            ocr_src = dst.with_name(dst.stem + ".ocr-tmp.pdf")
            warnings += ocr.warning(_ocr_copy(doc, ocr_src, progress))
            src = ocr_src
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
        if ocr_src:
            ocr_src.unlink(missing_ok=True)

    progress(0.97, "Ajustando marcadores…")
    _fix_symbol_bullets(dst)
    return warnings
