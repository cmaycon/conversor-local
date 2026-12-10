"""Caminhos do aplicativo.

Tudo fica dentro da pasta do programa (modo portátil): nada é gravado no
perfil do usuário do Windows, então a pasta pode ser levada num pendrive.
"""

from __future__ import annotations

import sys
from pathlib import Path


def app_root() -> Path:
    if getattr(sys, "frozen", False):  # executável gerado pelo PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Configurações e perfil do LibreOffice (não vai para o Git)."""
    path = app_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def vendor_dir() -> Path:
    """Programas embutidos: LibreOffice Portable, fontes, modelos de IA."""
    return app_root() / "vendor"
