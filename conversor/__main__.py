"""Ponto de entrada.

    python -m conversor                         -> abre a interface
    python -m conversor arquivo.pdf --para docx -> converte pela linha de comando
"""

from __future__ import annotations

import argparse
import multiprocessing
import sys


def _cli(argv: list[str]) -> int:
    from .core import ConversionError, ConversionOptions, Engine, Format, Mode, convert

    parser = argparse.ArgumentParser(prog="conversor", description="Conversor local PDF/Word/PowerPoint")
    parser.add_argument("arquivos", nargs="+", help="arquivos de entrada")
    parser.add_argument("--para", required=True, choices=[f.value for f in Format])
    parser.add_argument("--modo", choices=[m.value for m in Mode], default=Mode.VISUAL.value)
    parser.add_argument("--motor", choices=[e.value for e in Engine], default=Engine.LIBREOFFICE.value)
    parser.add_argument("--saida", help="pasta de saída (padrão: a mesma do arquivo)")
    parser.add_argument("--sem-texto-editavel", action="store_true", help="PDF->PPTX só com imagens")
    args = parser.parse_args(argv)

    options = ConversionOptions(
        engine=Engine(args.motor), mode=Mode(args.modo), editable_text=not args.sem_texto_editavel
    )
    failures = 0
    for path in args.arquivos:
        try:
            result = convert(path, Format(args.para), options, args.saida)
            print(f"OK  {path} -> {result.output}")
            for warning in result.warnings:
                print(f"    aviso: {warning}")
        except ConversionError as exc:
            failures += 1
            print(f"ERRO {path}: {exc}", file=sys.stderr)
    return 1 if failures else 0


def main() -> int:
    multiprocessing.freeze_support()  # necessário no executável do PyInstaller
    if len(sys.argv) > 1:
        return _cli(sys.argv[1:])
    from .ui.app import run

    return run()


if __name__ == "__main__":
    sys.exit(main())
