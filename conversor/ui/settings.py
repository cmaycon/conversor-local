"""Configurações do usuário, salvas em data/settings.json (dentro da pasta do app)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from ..core import ConversionOptions, Engine, Mode
from ..paths import data_dir

FILE_NAME = "settings.json"


@dataclass
class Settings:
    engine: str = Engine.LIBREOFFICE.value
    mode: str = Mode.VISUAL.value
    libreoffice_path: str = ""
    image_dpi: int = 150
    editable_text: bool = True
    ocr: bool = True
    output_dir: str = ""  # vazio = mesma pasta do arquivo de origem

    @classmethod
    def load(cls) -> "Settings":
        path = data_dir() / FILE_NAME
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        settings = cls(**known)
        # Valores inválidos (arquivo editado à mão) voltam ao padrão
        if settings.engine not in {e.value for e in Engine}:
            settings.engine = Engine.LIBREOFFICE.value
        if settings.mode not in {m.value for m in Mode}:
            settings.mode = Mode.VISUAL.value
        return settings

    def save(self) -> None:
        path = data_dir() / FILE_NAME
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    def to_options(self) -> ConversionOptions:
        return ConversionOptions(
            engine=Engine(self.engine),
            mode=Mode(self.mode),
            editable_text=self.editable_text,
            ocr=self.ocr,
            image_dpi=self.image_dpi,
            libreoffice_path=self.libreoffice_path,
        )
