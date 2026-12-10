"""Identidade visual: cores, fontes e folha de estilo (QSS).

Conceito "mesa de documentos": fundo azul-acinzentado como uma mesa, conteúdo
em papel branco, texto em tinta azul-marinho e um único destaque verde-petróleo
(seguro, offline). As cores dos formatos seguem as que todo mundo já associa a
PDF, Word e PowerPoint.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

from ..core import Format

# QSS exige barras normais no caminho das imagens
ASSETS = (Path(__file__).resolve().parent / "assets").as_posix()

DESK = "#EDF0F4"
PAPER = "#FFFFFF"
PAPER_SOFT = "#F7F8FA"
INK = "#1D2840"
INK_SOFT = "#5A6479"
INK_FAINT = "#8A93A6"
LINE = "#D8DDE6"
LINE_SOFT = "#E6EAF0"

ACCENT = "#0F7B6C"
ACCENT_HOVER = "#0B6458"
ACCENT_TINT = "#E2F1EE"
DANGER = "#C2362F"
DANGER_TINT = "#FBEAEA"
WARNING = "#9A5A00"
WARNING_TINT = "#FDF3E1"

FORMAT_COLORS = {
    Format.PDF: "#D23B32",
    Format.DOCX: "#2D5BAA",
    Format.PPTX: "#D2622A",
}
FORMAT_TINTS = {
    Format.PDF: "#FBE7E5",
    Format.DOCX: "#E4ECF8",
    Format.PPTX: "#FBEBE1",
}


def _pick(*families: str) -> str:
    available = set(QFontDatabase.families())
    return next((f for f in families if f in available), families[-1])


class Fonts:
    """Famílias resolvidas depois que a QApplication existe."""

    text = "Segoe UI"
    display = "Segoe UI"

    @classmethod
    def load(cls) -> None:
        cls.text = _pick("Segoe UI Variable Text", "Segoe UI")
        cls.display = _pick("Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI")


def font(size: float, weight: QFont.Weight = QFont.Normal, display: bool = False) -> QFont:
    f = QFont(Fonts.display if display else Fonts.text)
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def stylesheet() -> str:
    t, d = Fonts.text, Fonts.display
    return f"""
* {{ font-family: "{t}"; font-size: 10pt; color: {INK}; }}
QMainWindow, #Desk {{ background: {DESK}; }}
QToolTip {{ background: {INK}; color: white; border: none; padding: 6px 8px; }}

/* ---------------- barra lateral ---------------- */
#Sidebar {{ background: {PAPER}; border-right: 1px solid {LINE}; }}
#Brand {{ font-family: "{d}"; font-size: 13pt; font-weight: 600; }}
#NavButton {{
    text-align: left; padding: 9px 12px; border: none; border-radius: 8px;
    background: transparent; font-size: 10.5pt; color: {INK_SOFT};
}}
#NavButton:hover {{ background: {PAPER_SOFT}; color: {INK}; }}
#NavButton:checked {{ background: {ACCENT_TINT}; color: {ACCENT}; font-weight: 600; }}
#PrivacyNote {{ color: {INK_SOFT}; font-size: 8.5pt; }}
#Version {{ color: {INK_FAINT}; font-size: 8pt; }}

/* ---------------- tipografia ---------------- */
#H1 {{ font-family: "{d}"; font-size: 21pt; font-weight: 600; }}
#H2 {{ font-family: "{d}"; font-size: 12.5pt; font-weight: 600; }}
#H3 {{ font-size: 10.5pt; font-weight: 600; }}
#Lead {{ color: {INK_SOFT}; font-size: 10.5pt; }}
#Muted {{ color: {INK_SOFT}; }}
#Faint {{ color: {INK_FAINT}; font-size: 9pt; }}
#FieldLabel {{ color: {INK_SOFT}; font-size: 9pt; font-weight: 600; }}

/* ---------------- superfícies ---------------- */
#Paper {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 12px; }}
#ToolCard {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 12px; }}
#ToolCard:hover {{ border-color: {ACCENT}; background: #FCFEFD; }}
#ToolTitle {{ font-family: "{d}"; font-size: 12pt; font-weight: 600; }}
#ToolText {{ color: {INK_SOFT}; font-size: 9.5pt; }}

#Tray {{ background: {PAPER}; border: 1.5px dashed #BAC2D0; border-radius: 12px; }}
#Tray[hover="true"] {{ border-color: {ACCENT}; background: #F4FAF9; }}
#TrayTitle {{ font-family: "{d}"; font-size: 12pt; font-weight: 600; }}

#DropOverlay {{ background: rgba(237, 240, 244, 225); border: 2px dashed {ACCENT}; border-radius: 16px; }}
#DropOverlayText {{ font-family: "{d}"; font-size: 15pt; font-weight: 600; color: {ACCENT}; }}

/* ---------------- arquivos ---------------- */
#FileRow {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 10px; }}
#FileRow[state="done"] {{ border-color: #B9DDD6; }}
#FileRow[state="error"] {{ border-color: #EBC3C0; }}
#FileName {{ font-weight: 600; font-size: 10pt; }}
#FileStatus {{ color: {INK_SOFT}; font-size: 9pt; }}
#FileStatus[state="done"] {{ color: {ACCENT}; font-weight: 600; }}
#FileStatus[state="error"] {{ color: {DANGER}; font-weight: 600; }}
#Notice {{ border-radius: 6px; padding: 6px 8px; font-size: 9pt; }}
#Notice[kind="warning"] {{ background: {WARNING_TINT}; color: {WARNING}; }}
#Notice[kind="error"] {{ background: {DANGER_TINT}; color: {DANGER}; }}

#Summary {{ background: {ACCENT_TINT}; border-radius: 10px; }}
#Summary[kind="error"] {{ background: {DANGER_TINT}; }}
#SummaryText {{ font-weight: 600; color: {ACCENT}; }}
#Summary[kind="error"] #SummaryText {{ color: {DANGER}; }}

QProgressBar {{
    background: {LINE_SOFT}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QProgressBar[state="error"]::chunk {{ background: {DANGER}; }}

/* ---------------- botões ---------------- */
QPushButton {{
    background: {PAPER}; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: #B9C1CF; background: {PAPER_SOFT}; }}
QPushButton:pressed {{ background: {LINE_SOFT}; }}
QPushButton:disabled {{ color: {INK_FAINT}; }}
QPushButton:focus {{ outline: none; border-color: {ACCENT}; }}
QPushButton#Primary {{
    background: {ACCENT}; color: white; border: none; font-weight: 600;
    padding: 10px 24px; font-size: 10.5pt;
}}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: #A9CFC9; color: #F2FAF8; }}
QPushButton#Ghost {{ background: transparent; border: none; color: {INK_SOFT}; padding: 6px 8px; }}
QPushButton#Ghost:hover {{ color: {INK}; background: {LINE_SOFT}; }}
QPushButton#Link {{ background: transparent; border: none; color: {ACCENT}; padding: 4px 2px; font-weight: 600; }}
QPushButton#Link:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}
QPushButton#Stop {{ color: {DANGER}; }}
QPushButton#IconButton {{ background: transparent; border: none; border-radius: 6px; padding: 5px; }}
QPushButton#IconButton:hover {{ background: {LINE_SOFT}; }}

/* controle segmentado */
#Segmented {{ background: {LINE_SOFT}; border-radius: 9px; }}
#Segment {{
    background: transparent; border: none; border-radius: 7px; padding: 6px 10px;
    color: {INK_SOFT}; font-weight: 600;
}}
#Segment:hover {{ color: {INK}; }}
#Segment:checked {{ background: {PAPER}; color: {INK}; border: 1px solid {LINE}; }}

/* opção com explicação (modo Visual/Estrutural) */
#Choice {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 10px; }}
#Choice:hover {{ border-color: #B9C1CF; }}
#Choice[selected="true"] {{ border: 1.5px solid {ACCENT}; background: #F6FBFA; }}

/* ---------------- campos ---------------- */
QLineEdit {{
    background: {PAPER}; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 9px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px; background: {PAPER}; border: 1.5px solid #B4BCCB;
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{ASSETS}/check.svg"); }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #C9CFDA; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #A9B1C1; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0; background: none;
}}
QMenu {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_TINT}; color: {ACCENT}; }}
QMenu::separator {{ height: 1px; background: {LINE_SOFT}; margin: 4px 6px; }}
QMessageBox {{ background: {PAPER}; }}
"""
