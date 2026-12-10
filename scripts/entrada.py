"""Ponto de entrada do executável portátil (usado pelo scripts/build.ps1)."""

import sys

from conversor.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
