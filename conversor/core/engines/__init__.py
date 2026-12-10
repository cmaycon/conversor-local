"""Motores que transformam Word/PowerPoint em PDF."""

from __future__ import annotations

from pathlib import Path

from ..formats import ConversionOptions, Engine
from . import libreoffice, msoffice


def office_to_pdf(src: Path, dst: Path, options: ConversionOptions) -> None:
    if options.engine is Engine.MSOFFICE:
        msoffice.to_pdf(src, dst)
    else:
        libreoffice.to_pdf(src, dst, options.libreoffice_path)


def engine_status(options: ConversionOptions) -> dict[Engine, bool]:
    return {
        Engine.LIBREOFFICE: libreoffice.is_available(options.libreoffice_path),
        Engine.MSOFFICE: msoffice.is_available(),
    }
