"""Cores e folha de estilo (QSS) da interface."""

from __future__ import annotations

from pathlib import Path

from ..core import Format

# QSS exige barras normais nos caminhos de imagem
ASSETS = (Path(__file__).resolve().parent / "assets").as_posix()

BG = "#F4F5F9"
SURFACE = "#FFFFFF"
BORDER = "#E3E6EE"
TEXT = "#1E2330"
MUTED = "#6B7285"
PRIMARY = "#4F46E5"
PRIMARY_HOVER = "#4338CA"
SUCCESS = "#16A34A"
WARNING = "#B45309"
DANGER = "#DC2626"

FORMAT_COLORS = {
    Format.PDF: "#E5322D",
    Format.DOCX: "#2B579A",
    Format.PPTX: "#D24726",
}

STYLESHEET = f"""
* {{
    font-family: "Segoe UI", sans-serif;
    font-size: 10pt;
    color: {TEXT};
}}
QMainWindow, #Page {{ background: {BG}; }}

/* ---------- barra lateral ---------- */
#Sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
#AppTitle {{ font-size: 14pt; font-weight: 700; padding: 4px 8px; }}
#AppSubtitle {{ color: {MUTED}; font-size: 9pt; padding: 0 8px 12px 8px; }}
#NavButton {{
    text-align: left; padding: 10px 14px; border: none; border-radius: 8px;
    background: transparent; font-size: 10.5pt;
}}
#NavButton:hover {{ background: #EEF0F6; }}
#NavButton:checked {{ background: #EEF0FF; color: {PRIMARY}; font-weight: 600; }}
#SidebarFooter {{ color: {MUTED}; font-size: 8.5pt; padding: 8px; }}

/* ---------- títulos ---------- */
#PageTitle {{ font-size: 18pt; font-weight: 700; }}
#PageSubtitle {{ color: {MUTED}; font-size: 10.5pt; }}
#SectionTitle {{ font-size: 11pt; font-weight: 600; }}
#Muted {{ color: {MUTED}; }}

/* ---------- cards de ferramentas ---------- */
#ToolCard {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px;
}}
#ToolCard:hover {{ border: 1px solid {PRIMARY}; }}
#ToolCardTitle {{ font-size: 12pt; font-weight: 600; }}
#ToolCardText {{ color: {MUTED}; }}

#Panel {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}

/* ---------- área de soltar arquivos ---------- */
#DropZone {{
    background: {SURFACE}; border: 2px dashed #C7CBE0; border-radius: 14px;
}}
#DropZone[active="true"] {{ border-color: {PRIMARY}; background: #F3F3FF; }}
#DropTitle {{ font-size: 12pt; font-weight: 600; }}

/* ---------- botões ---------- */
QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background: #F0F1F7; }}
QPushButton:disabled {{ color: #A0A5B5; }}
QPushButton#Primary {{
    background: {PRIMARY}; color: white; border: none; font-weight: 600;
    padding: 10px 26px; font-size: 10.5pt;
}}
QPushButton#Primary:hover {{ background: {PRIMARY_HOVER}; }}
QPushButton#Primary:disabled {{ background: #A5A1F0; color: #EEEEFF; }}
QPushButton#Danger {{ color: {DANGER}; }}
QPushButton#Link {{ border: none; background: transparent; color: {PRIMARY}; padding: 4px 6px; }}
QPushButton#Link:hover {{ text-decoration: underline; }}
QPushButton#IconButton {{ border: none; background: transparent; padding: 2px 6px; color: {MUTED}; }}
QPushButton#IconButton:hover {{ color: {DANGER}; }}

/* ---------- opções ---------- */
QRadioButton, QCheckBox {{ spacing: 8px; }}
#ModeCard {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px;
}}
#ModeCard[selected="true"] {{ border: 2px solid {PRIMARY}; background: #F7F7FF; }}
QComboBox, QLineEdit, QSpinBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 7px; padding: 6px 8px;
}}
QComboBox:focus, QLineEdit:focus {{ border-color: {PRIMARY}; }}

/* ---------- lista de arquivos ---------- */
#FileRow {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
#FileName {{ font-weight: 600; }}
#Badge {{ color: white; border-radius: 5px; padding: 2px 6px; font-size: 8pt; font-weight: 700; }}
QProgressBar {{
    background: #ECEEF4; border: none; border-radius: 4px; max-height: 8px; min-height: 8px;
}}
QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 4px; }}
QProgressBar[state="done"]::chunk {{ background: {SUCCESS}; }}
QProgressBar[state="error"]::chunk {{ background: {DANGER}; }}

QRadioButton::indicator, QCheckBox::indicator {{
    width: 16px; height: 16px; background: {SURFACE}; border: 1.5px solid #B8BDCF;
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QRadioButton::indicator:checked {{ border: 5px solid {PRIMARY}; width: 8px; height: 8px; }}
QCheckBox::indicator {{ border-radius: 4px; }}
QCheckBox::indicator:checked {{
    background: {PRIMARY}; border-color: {PRIMARY}; image: url("{ASSETS}/check.svg");
}}
QRadioButton::indicator:hover, QCheckBox::indicator:hover {{ border-color: {PRIMARY}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{ASSETS}/chevron-down.svg"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE}; border: 1px solid {BORDER}; selection-background-color: #EEF0FF;
    selection-color: {TEXT}; outline: none; padding: 4px;
}}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #CDD1DE; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #AEB3C5; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0; background: none;
}}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {TEXT}; color: white; border: none; padding: 6px; }}
"""


def badge_style(fmt: Format) -> str:
    return f"background: {FORMAT_COLORS[fmt]};"
