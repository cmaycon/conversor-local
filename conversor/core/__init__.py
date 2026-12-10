"""Motor de conversão (independente da interface).

Uso:
    from conversor.core import convert, Format, ConversionOptions
    result = convert("relatorio.pdf", Format.DOCX)
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .converters import CONVERTERS, has_modes, uses_engine
from .converters.common import Progress, no_progress
from .formats import (
    ConversionError,
    ConversionOptions,
    Engine,
    EngineNotAvailableError,
    Format,
    Mode,
    UnsupportedFormatError,
)

__all__ = [
    "ConversionError",
    "ConversionOptions",
    "ConversionResult",
    "Engine",
    "EngineNotAvailableError",
    "Format",
    "Mode",
    "UnsupportedFormatError",
    "convert",
    "has_modes",
    "output_path",
    "uses_engine",
]


@dataclass
class ConversionResult:
    source: Path
    output: Path
    warnings: list[str] = field(default_factory=list)


def output_path(src: Path, target: Format, out_dir: Path | None = None) -> Path:
    """Caminho de saída sem sobrescrever nada: 'arquivo (1).docx', 'arquivo (2).docx'…"""
    folder = out_dir or src.parent
    candidate = folder / (src.stem + target.extension)
    n = 1
    while candidate.exists():
        candidate = folder / f"{src.stem} ({n}){target.extension}"
        n += 1
    return candidate


def convert(
    src: str | Path,
    target: Format,
    options: ConversionOptions | None = None,
    out_dir: str | Path | None = None,
    progress: Progress = no_progress,
) -> ConversionResult:
    src = Path(src).resolve()
    options = options or ConversionOptions()
    if not src.is_file():
        raise ConversionError(f"Arquivo não encontrado: {src}")

    source_format = Format.from_path(src)
    if source_format is target:
        raise ConversionError(f"O arquivo já está no formato {target.label}.")
    converter = CONVERTERS.get((source_format, target))
    if converter is None:
        raise UnsupportedFormatError(f"Conversão {source_format.label} → {target.label} não suportada.")

    folder = Path(out_dir).resolve() if out_dir else src.parent
    folder.mkdir(parents=True, exist_ok=True)

    # Gera num arquivo temporário e só move no final: uma conversão que
    # falha ou é cancelada nunca deixa um arquivo pela metade.
    fd, tmp_name = tempfile.mkstemp(suffix=target.extension, prefix="conversor-")
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.unlink()
    try:
        warnings = converter(src, tmp, options, progress)
        if not tmp.is_file() or tmp.stat().st_size == 0:
            raise ConversionError("A conversão não gerou nenhum arquivo.")
        final = output_path(src, target, folder)
        shutil.move(str(tmp), str(final))
    finally:
        tmp.unlink(missing_ok=True)

    progress(1.0, "Concluído")
    return ConversionResult(src, final, warnings)
