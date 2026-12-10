"""Gera PDF a partir de Word/PowerPoint usando o LibreOffice em modo headless."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ...paths import data_dir, vendor_dir
from ..formats import ConversionError, EngineNotAvailableError

TIMEOUT_SECONDS = 600


def _candidates(configured: str = "") -> list[Path]:
    paths: list[Path] = []
    if configured:
        paths.append(Path(configured))
    if os.environ.get("CONVERSOR_SOFFICE"):
        paths.append(Path(os.environ["CONVERSOR_SOFFICE"]))
    vendor = vendor_dir()
    paths += [
        # LibreOffice Portable (PortableApps.com)
        vendor / "LibreOfficePortable" / "App" / "libreoffice" / "program" / "soffice.exe",
        # Instalação "extraída" (msiexec /a) copiada para vendor\libreoffice
        vendor / "libreoffice" / "program" / "soffice.exe",
        vendor / "LibreOffice" / "program" / "soffice.exe",
    ]
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base:
            paths.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
    return paths


def find_soffice(configured: str = "") -> Path | None:
    for path in _candidates(configured):
        if path.is_file():
            return path
    found = shutil.which("soffice")
    return Path(found) if found else None


def is_available(configured: str = "") -> bool:
    return find_soffice(configured) is not None


def to_pdf(src: Path, dst: Path, configured_path: str = "") -> None:
    soffice = find_soffice(configured_path)
    if soffice is None:
        raise EngineNotAvailableError(
            "LibreOffice não encontrado. Coloque o LibreOffice Portable na pasta "
            "'vendor', informe o caminho em Configurações ou escolha o motor "
            "Microsoft Office."
        )

    # Perfil próprio dentro da pasta do app: não interfere num LibreOffice
    # aberto pelo usuário e mantém o programa portátil.
    profile = (data_dir() / "libreoffice-profile").resolve().as_uri()

    with tempfile.TemporaryDirectory(prefix="conversor-lo-") as outdir:
        cmd = [
            str(soffice),
            f"-env:UserInstallation={profile}",
            "--headless",
            "--invisible",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--convert-to",
            "pdf",
            "--outdir",
            outdir,
            str(src),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ConversionError("O LibreOffice demorou demais para converter o arquivo.") from None

        produced = Path(outdir) / (src.stem + ".pdf")
        if not produced.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()
            raise ConversionError(
                "O LibreOffice não conseguiu gerar o PDF."
                + (f"\nDetalhes: {detail}" if detail else "")
            )
        shutil.move(str(produced), str(dst))
