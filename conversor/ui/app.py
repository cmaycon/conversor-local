"""Janela principal."""

from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from . import icons, theme
from .assistant_page import AssistantPage
from .pages import ConvertPage, SettingsPage, ToolsPage
from .pdf_tools_page import PdfToolPage
from .settings import Settings
from .widgets import BrandMark, label

NAV = (
    ("tools", "convert", "Converter"),
    ("assistant", "sparkle", "Assistente"),
    ("settings", "settings", "Configurações"),
)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Conversor Local")
        self.resize(1200, 780)
        self.setMinimumSize(1000, 660)
        self.settings = Settings.load()

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)
        root.addWidget(self._sidebar())

        self.stack = QStackedWidget()
        self.tools_page = ToolsPage()
        self.convert_page = ConvertPage(self.settings)
        self.pdf_page = PdfToolPage(self.settings)
        self.assistant_page = AssistantPage(self.settings)
        self.settings_page = SettingsPage(self.settings)
        for page in (self.tools_page, self.convert_page, self.pdf_page, self.assistant_page,
                     self.settings_page):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        self.tools_page.tool_selected.connect(self.open_tool)
        self.tools_page.files_dropped.connect(self.open_tool_with_files)
        self.tools_page.pdf_tool_selected.connect(self.open_pdf_tool)
        self.tools_page.pdf_tool_dropped.connect(self.open_pdf_tool_with_files)
        self.convert_page.back_requested.connect(lambda: self.navigate("tools"))
        self.pdf_page.back_requested.connect(lambda: self.navigate("tools"))
        self.navigate("tools")

    def _sidebar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("Sidebar")
        bar.setFixedWidth(232)
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(16, 22, 16, 18)
        lay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.addWidget(BrandMark(30))
        brand.addWidget(label("Conversor Local", "Brand"))
        brand.addStretch()
        lay.addLayout(brand)
        lay.addSpacing(22)

        self.nav = QButtonGroup(self)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, icon_name, text in NAV:
            btn = QPushButton(text)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIcon(icons.icon(icon_name, theme.INK_SOFT, 20, active_color=theme.ACCENT))
            btn.setIconSize(QSize(20, 20))
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav.addButton(btn)
            self.nav_buttons[key] = btn
            lay.addWidget(btn)
        lay.addStretch()

        privacy = QHBoxLayout()
        privacy.setSpacing(8)
        lock = QLabel()
        lock.setPixmap(icons.pixmap("lock", theme.ACCENT, 16))
        privacy.addWidget(lock, 0, Qt.AlignTop)
        privacy.addWidget(label("Funciona sem internet. Seus arquivos não saem deste computador.",
                                "PrivacyNote", wrap=True), 1)
        lay.addLayout(privacy)
        lay.addSpacing(10)
        lay.addWidget(label(f"Versão {__version__}", "Version"))
        return bar

    # ------------------------------------------------------------- navegação
    def open_pdf_tool(self, operation: str) -> None:
        if self.convert_page.is_busy():
            self.stack.setCurrentWidget(self.convert_page)
            return
        if not self.pdf_page.is_busy():
            self.pdf_page.configure(operation)
        self.stack.setCurrentWidget(self.pdf_page)
        self.nav_buttons["tools"].setChecked(True)

    def open_pdf_tool_with_files(self, operation: str, files) -> None:
        self.open_pdf_tool(operation)
        if not self.pdf_page.is_busy():
            # Arquivos arrastados agora substituem a lista anterior, na ordem
            # em que vieram (o primeiro é o A / a camada de baixo)
            self.pdf_page.clear_files()
        self.pdf_page.add_files(files)

    def open_tool(self, src, dst) -> None:
        if self.pdf_page.is_busy():
            self.stack.setCurrentWidget(self.pdf_page)
            return
        if self.convert_page.is_busy():
            self.stack.setCurrentWidget(self.convert_page)
            return
        self.convert_page.configure(src, dst)
        self.stack.setCurrentWidget(self.convert_page)
        self.nav_buttons["tools"].setChecked(True)

    def open_tool_with_files(self, src, dst, files) -> None:
        self.open_tool(src, dst)
        self.convert_page.add_files(files)

    def navigate(self, key: str) -> None:
        self.nav_buttons[key].setChecked(True)
        if key == "tools":
            # Volta para a conversão em andamento, se houver
            if self.convert_page.is_busy():
                self.stack.setCurrentWidget(self.convert_page)
            elif self.pdf_page.is_busy():
                self.stack.setCurrentWidget(self.pdf_page)
            else:
                self.stack.setCurrentWidget(self.tools_page)
        elif key == "assistant":
            self.stack.setCurrentWidget(self.assistant_page)
        else:
            self.settings_page.refresh_status()
            self.stack.setCurrentWidget(self.settings_page)

    def closeEvent(self, event: QCloseEvent) -> None:
        busy = [page for page in (self.convert_page, self.pdf_page) if page.is_busy()]
        if busy:
            answer = QMessageBox.question(
                self, "Conversão em andamento",
                "Ainda há arquivos sendo processados. Parar e fechar o programa?",
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            for page in busy:
                page.worker.cancel()
                page.worker.wait(8000)
        self.assistant_page.shutdown()  # fecha o motor de IA junto com o programa
        event.accept()


def _app_icon() -> QIcon:
    ico = QIcon()
    for size in (16, 24, 32, 48, 64, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        BrandMark(size).render(pm)
        ico.addPixmap(pm)
    return ico


def run() -> int:
    if sys.platform == "win32":
        # Ícone e agrupamento próprios na barra de tarefas do Windows
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ConversorLocal.App")

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Conversor Local")
    app.setStyle("Fusion")
    theme.Fonts.load()
    app.setFont(theme.font(10))
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(_app_icon())
    window = MainWindow()
    window.show()
    return app.exec()
