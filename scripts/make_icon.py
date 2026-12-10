"""Gera o ícone .ico do executável a partir do logotipo desenhado pelo app."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from conversor.ui.app import _app_icon  # noqa: E402


def main(dst: str) -> None:
    app = QApplication([])  # noqa: F841 (o QIcon precisa de uma aplicação)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    _app_icon().pixmap(256, 256).save(buffer, "PNG")
    from io import BytesIO

    image = Image.open(BytesIO(bytes(buffer.data()))).convert("RGBA")
    image.save(dst, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    main(sys.argv[1])
