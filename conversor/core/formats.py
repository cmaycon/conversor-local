"""Formatos de arquivo suportados e opções de conversão."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Format(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"

    @property
    def label(self) -> str:
        return {"pdf": "PDF", "docx": "Word", "pptx": "PowerPoint"}[self.value]

    @property
    def extension(self) -> str:
        return "." + self.value

    @classmethod
    def from_path(cls, path: str | Path) -> "Format":
        ext = Path(path).suffix.lower().lstrip(".")
        try:
            return cls(ext)
        except ValueError:
            raise UnsupportedFormatError(
                f"Formato não suportado: '{Path(path).suffix or '(sem extensão)'}'. "
                "Use arquivos .pdf, .docx ou .pptx."
            ) from None


class Mode(str, Enum):
    """Como converter entre Word e PowerPoint."""

    VISUAL = "visual"          # passa pelo PDF: página <-> slide, fiel na aparência
    STRUCTURAL = "structural"  # títulos <-> slides, editável


class Engine(str, Enum):
    """Motor usado para gerar PDF a partir de Word/PowerPoint."""

    LIBREOFFICE = "libreoffice"
    MSOFFICE = "msoffice"

    @property
    def label(self) -> str:
        return {"libreoffice": "LibreOffice", "msoffice": "Microsoft Office"}[self.value]


@dataclass
class ConversionOptions:
    engine: Engine = Engine.LIBREOFFICE
    mode: Mode = Mode.VISUAL
    # PDF -> PPTX: True = texto editável sobre o fundo; False = só imagem da página
    editable_text: bool = True
    # Resolução das imagens geradas (fundos de slide, páginas como imagem)
    image_dpi: int = 150
    # Caminho do soffice.exe (vazio = detectar automaticamente)
    libreoffice_path: str = ""
    # Ler o texto de páginas escaneadas com OCR (se os idiomas estiverem instalados)
    ocr: bool = True


class ConversionError(Exception):
    """Erro com mensagem amigável para mostrar ao usuário."""


class UnsupportedFormatError(ConversionError):
    pass


class EngineNotAvailableError(ConversionError):
    pass
