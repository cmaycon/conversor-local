"""Ícones vetoriais (SVG) coloridos em tempo de execução.

Os desenhos usam ``currentColor`` e são pintados na cor pedida, então o mesmo
ícone serve para o estado normal, selecionado e desabilitado.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

_STROKE = (
    'fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round"'
)

_PATHS = {
    # duas folhas trocando de lugar
    "convert": f'<g {_STROKE}><path d="M5 3h7l3 3v6"/><path d="M5 3v14h5"/>'
               f'<path d="M15 21H9"/><path d="M19 13v8"/><path d="M14 16l3-3 3 3"/></g>',
    "sparkle": f'<g {_STROKE}><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>'
               f'<path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></g>',
    "settings": f'<g {_STROKE}><path d="M4 7h10"/><path d="M18 7h2"/><circle cx="16" cy="7" r="2"/>'
                f'<path d="M4 17h2"/><path d="M10 17h10"/><circle cx="8" cy="17" r="2"/></g>',
    "upload": f'<g {_STROKE}><path d="M12 15V4"/><path d="M7 9l5-5 5 5"/>'
              f'<path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></g>',
    "folder": f'<g {_STROKE}><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5'
              f'a2 2 0 0 1-2-2z"/></g>',
    "open": f'<g {_STROKE}><path d="M14 4h6v6"/><path d="M20 4l-9 9"/>'
            f'<path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/></g>',
    "close": f'<g {_STROKE}><path d="M6 6l12 12"/><path d="M18 6L6 18"/></g>',
    "check": f'<g {_STROKE}><path d="M5 12.5l4.5 4.5L19 7.5"/></g>',
    "alert": f'<g {_STROKE}><path d="M12 4l9 16H3z"/><path d="M12 10v4"/><path d="M12 17.5v.01"/></g>',
    "lock": f'<g {_STROKE}><rect x="5" y="11" width="14" height="9" rx="2"/>'
            f'<path d="M8 11V8a4 4 0 0 1 8 0v3"/></g>',
    "back": f'<g {_STROKE}><path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/></g>',
    "arrow": f'<g {_STROKE}><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></g>',
    "trash": f'<g {_STROKE}><path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/>'
             f'<path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/><path d="M9 7V4h6v3"/></g>',
    "stop": f'<g {_STROKE}><rect x="6" y="6" width="12" height="12" rx="2"/></g>',
    "chevron": f'<g {_STROKE}><path d="M6 9l6 6 6-6"/></g>',
    "up": f'<g {_STROKE}><path d="M6 15l6-6 6 6"/></g>',
    "down": f'<g {_STROKE}><path d="M6 9l6 6 6-6"/></g>',
    # páginas empilhadas (juntar) e camadas (sobrepor)
    "merge": f'<g {_STROKE}><rect x="4" y="3" width="10" height="13" rx="1.5"/>'
             f'<path d="M18 7v12a2 2 0 0 1-2 2H8"/></g>',
    "layers": f'<g {_STROKE}><path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/></g>',
}


def svg(name: str, color: str) -> bytes:
    body = _PATHS[name].replace("currentColor", color)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'.encode()


@lru_cache(maxsize=256)
def pixmap(name: str, color: str, size: int = 20) -> QPixmap:
    ratio = QApplication.instance().devicePixelRatio() if QApplication.instance() else 1.0
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    renderer = QSvgRenderer(QByteArray(svg(name, color)))
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter, QRectF(0, 0, pm.width(), pm.height()))
    painter.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str, size: int = 20, active_color: str | None = None) -> QIcon:
    """Ícone com cor normal e, opcionalmente, outra cor para o estado selecionado."""
    ico = QIcon()
    ico.addPixmap(pixmap(name, color, size), QIcon.Normal, QIcon.Off)
    if active_color:
        ico.addPixmap(pixmap(name, active_color, size), QIcon.Normal, QIcon.On)
        ico.addPixmap(pixmap(name, active_color, size), QIcon.Active, QIcon.On)
    return ico


ICON_SIZE = QSize(20, 20)
