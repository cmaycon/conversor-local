"""Janela principal."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from . import theme
from .pages import AssistantPage, ConvertPage, SettingsPage, ToolsPage
from .settings import Settings
from .widgets import label


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Conversor Local")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)
        self.settings = Settings.load()

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)

        # Barra lateral
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 20, 14, 14)
        side.setSpacing(4)
        side.addWidget(label("Conversor Local", "AppTitle"))
        side.addWidget(label("PDF · Word · PowerPoint", "AppSubtitle"))

        self.nav = QButtonGroup(self)
        self.nav_buttons = {}
        for key, text in (("tools", "⇄   Ferramentas"), ("assistant", "✦   Assistente IA"),
                          ("settings", "⚙   Configurações")):
            btn = QPushButton(text)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav.addButton(btn)
            self.nav_buttons[key] = btn
            side.addWidget(btn)
        side.addStretch()
        side.addWidget(label(f"v{__version__} · 100% offline", "SidebarFooter"))
        root.addWidget(sidebar)

        # Páginas
        self.stack = QStackedWidget()
        self.tools_page = ToolsPage()
        self.convert_page = ConvertPage(self.settings)
        self.assistant_page = AssistantPage()
        self.settings_page = SettingsPage(self.settings)
        for page in (self.tools_page, self.convert_page, self.assistant_page, self.settings_page):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        self.tools_page.tool_selected.connect(self.open_tool)
        self.convert_page.back_requested.connect(lambda: self.navigate("tools"))
        self.navigate("tools")

    def open_tool(self, src, dst) -> None:
        self.convert_page.configure(src, dst)
        self.stack.setCurrentWidget(self.convert_page)
        self.nav_buttons["tools"].setChecked(True)

    def navigate(self, key: str) -> None:
        self.nav_buttons[key].setChecked(True)
        if key == "tools":
            # Volta para a conversão em andamento, se houver
            page = self.convert_page if self.convert_page.is_busy() else self.tools_page
            self.stack.setCurrentWidget(page)
        elif key == "assistant":
            self.stack.setCurrentWidget(self.assistant_page)
        else:
            self.settings_page.refresh_status()
            self.stack.setCurrentWidget(self.settings_page)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.convert_page.is_busy():
            answer = QMessageBox.question(
                self, "Conversão em andamento",
                "Há uma conversão em andamento. Deseja cancelar e sair?",
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.convert_page.worker.cancel()
            self.convert_page.worker.wait(8000)
        event.accept()


def run() -> int:
    if sys.platform == "win32":
        # Ícone/agrupamento próprios na barra de tarefas do Windows
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ConversorLocal.App")

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Conversor Local")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(theme.STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()
