"""Tabela de conversões: (origem, destino) -> função."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..engines import office_to_pdf
from ..formats import ConversionOptions, Format, Mode
from . import docx_to_pptx, pdf_to_docx, pdf_to_docx_layout, pdf_to_pptx, pptx_to_docx
from .common import Progress

Converter = Callable[[Path, Path, ConversionOptions, Progress], list[str]]


def _office_to_pdf(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
    progress(None, f"Gerando PDF com {options.engine.label}…")
    office_to_pdf(src, dst, options)
    return []


def _by_mode(visual: Converter, structural: Converter) -> Converter:
    def run(src: Path, dst: Path, options: ConversionOptions, progress: Progress) -> list[str]:
        fn = structural if options.mode is Mode.STRUCTURAL else visual
        return fn(src, dst, options, progress)

    return run


CONVERTERS: dict[tuple[Format, Format], Converter] = {
    (Format.DOCX, Format.PDF): _office_to_pdf,
    (Format.PPTX, Format.PDF): _office_to_pdf,
    (Format.PDF, Format.DOCX): _by_mode(pdf_to_docx_layout.convert, pdf_to_docx.convert),
    (Format.PDF, Format.PPTX): pdf_to_pptx.convert,
    (Format.DOCX, Format.PPTX): _by_mode(docx_to_pptx.convert_visual, docx_to_pptx.convert_structural),
    (Format.PPTX, Format.DOCX): _by_mode(pptx_to_docx.convert_visual, pptx_to_docx.convert_structural),
}


def uses_engine(src: Format, dst: Format, mode: Mode) -> bool:
    """Se a conversão precisa do motor de PDF (LibreOffice/Office)."""
    if dst is Format.PDF:
        return True
    return {src, dst} == {Format.DOCX, Format.PPTX} and mode is Mode.VISUAL


def has_modes(src: Format, dst: Format) -> bool:
    return {src, dst} == {Format.DOCX, Format.PPTX} or (src, dst) == (Format.PDF, Format.DOCX)
