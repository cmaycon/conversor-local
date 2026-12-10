"""Gera PDF usando o Microsoft Word/PowerPoint instalados (automação COM).

Fidelidade máxima, mas só funciona se o Office estiver instalado na máquina.
"""

from __future__ import annotations

import winreg
from pathlib import Path

from ..formats import ConversionError, EngineNotAvailableError, Format

WD_EXPORT_FORMAT_PDF = 17
PP_SAVE_AS_PDF = 32
MSO_AUTOMATION_SECURITY_FORCE_DISABLE = 3


def _prog_id_registered(prog_id: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog_id + r"\CLSID"):
            return True
    except OSError:
        return False


def is_available(fmt: Format | None = None) -> bool:
    word = _prog_id_registered("Word.Application")
    ppt = _prog_id_registered("PowerPoint.Application")
    if fmt is Format.DOCX:
        return word
    if fmt is Format.PPTX:
        return ppt
    return word and ppt


def to_pdf(src: Path, dst: Path) -> None:
    fmt = Format.from_path(src)
    if not is_available(fmt):
        app = "Word" if fmt is Format.DOCX else "PowerPoint"
        raise EngineNotAvailableError(
            f"Microsoft {app} não está instalado nesta máquina. "
            "Escolha o motor LibreOffice."
        )

    import pythoncom
    import win32com.client

    if fmt not in (Format.DOCX, Format.PPTX):
        raise ConversionError("O motor Microsoft Office só converte Word e PowerPoint.")
    export = _word_to_pdf if fmt is Format.DOCX else _powerpoint_to_pdf

    pythoncom.CoInitialize()
    try:
        # De vez em quando o Office termina a exportação sem erro e sem gerar o
        # arquivo (instância anterior ainda fechando, por exemplo): tenta de novo.
        for _attempt in range(2):
            export(win32com.client, src, dst)
            if dst.is_file() and dst.stat().st_size > 0:
                break
    except ConversionError:
        raise
    except Exception as exc:  # erros COM vêm com mensagens pouco amigáveis
        raise ConversionError(f"O Microsoft Office não conseguiu gerar o PDF: {exc}") from exc
    finally:
        pythoncom.CoUninitialize()


def _word_to_pdf(client, src: Path, dst: Path) -> None:
    # DispatchEx cria uma instância nova: não mexe nos documentos que o
    # usuário estiver editando.
    word = client.DispatchEx("Word.Application")
    try:
        word.Visible = False
        word.DisplayAlerts = 0
        word.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE  # sem macros
        doc = word.Documents.Open(
            str(src), ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False
        )
        try:
            doc.ExportAsFixedFormat(str(dst), WD_EXPORT_FORMAT_PDF)
        finally:
            doc.Close(False)
    finally:
        word.Quit()


def _powerpoint_to_pdf(client, src: Path, dst: Path) -> None:
    # O PowerPoint só tem uma instância por usuário: se ele já estiver aberto,
    # não podemos fechá-lo no final.
    ppt = client.DispatchEx("PowerPoint.Application")
    try:
        ppt.AutomationSecurity = MSO_AUTOMATION_SECURITY_FORCE_DISABLE
        pres = ppt.Presentations.Open(str(src), ReadOnly=True, Untitled=False, WithWindow=False)
        try:
            pres.SaveAs(str(dst), PP_SAVE_AS_PDF)
        finally:
            pres.Close()
    finally:
        if ppt.Presentations.Count == 0 and ppt.Windows.Count == 0:
            ppt.Quit()
