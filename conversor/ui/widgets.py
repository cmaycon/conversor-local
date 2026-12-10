"""Componentes visuais reutilizáveis."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core import Format
from . import theme


def repolish(widget: QWidget) -> None:
    """Reaplica o QSS depois de mudar uma propriedade dinâmica."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


class Badge(QLabel):
    def __init__(self, fmt: Format, parent=None) -> None:
        super().__init__(fmt.value.upper(), parent)
        self.setObjectName("Badge")
        self.setStyleSheet(theme.badge_style(fmt))
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(20)


def soft_shadow(widget: QWidget, blur: int = 18) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 2)
    effect.setColor(QColor(30, 35, 60, 28))
    widget.setGraphicsEffect(effect)


class ClickableFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ToolCard(ClickableFrame):
    def __init__(self, src: Format, dst: Format, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolCard")
        self.setMinimumSize(230, 140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        soft_shadow(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        badges = QHBoxLayout()
        badges.setSpacing(6)
        badges.addWidget(Badge(src))
        badges.addWidget(label("→", "Muted"))
        badges.addWidget(Badge(dst))
        badges.addStretch()
        layout.addLayout(badges)
        layout.addWidget(label(title, "ToolCardTitle"))
        layout.addWidget(label(text, "ToolCardText", wrap=True))
        layout.addStretch()


class DropZone(ClickableFrame):
    """Área para arrastar arquivos ou clicar e escolher."""

    files_added = Signal(list)

    def __init__(self, accepted: Format, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        self.accepted = accepted

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(6)
        icon = label("⇪", "DropTitle")
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(f"font-size: 26pt; color: {theme.PRIMARY};")
        self.title = label("", "DropTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.hint = label("ou clique para escolher — vários arquivos de uma vez", "Muted")
        self.hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        self.set_format(accepted)
        self.clicked.connect(self._choose)

    def set_format(self, fmt: Format) -> None:
        self.accepted = fmt
        self.title.setText(f"Arraste arquivos {fmt.label} ({fmt.extension}) aqui")

    def _choose(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            f"Escolher arquivos {self.accepted.label}",
            "",
            f"{self.accepted.label} (*{self.accepted.extension})",
        )
        if files:
            self.files_added.emit([Path(f) for f in files])

    def _paths(self, event) -> list[Path]:
        if not event.mimeData().hasUrls():
            return []
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        return [p for p in paths if p.suffix.lower() == self.accepted.extension]

    def _set_active(self, active: bool) -> None:
        self.setProperty("active", active)
        repolish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._paths(event):
            event.acceptProposedAction()
            self._set_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_active(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_active(False)
        paths = self._paths(event)
        if paths:
            event.acceptProposedAction()
            self.files_added.emit(paths)


class FileRow(QFrame):
    """Uma linha da lista: nome, status, barra de progresso e ações."""

    remove_requested = Signal(object)
    open_requested = Signal(object)
    folder_requested = Signal(object)

    def __init__(self, path: Path, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("FileRow")
        self.path = path
        self.output: Path | None = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(12)
        outer.addWidget(Badge(Format.from_path(path)))

        middle = QVBoxLayout()
        middle.setSpacing(4)
        top = QHBoxLayout()
        self.name = label(path.name, "FileName")
        self.name.setToolTip(str(path))
        self.status = label("Pronto para converter", "Muted")
        top.addWidget(self.name, 1)
        top.addWidget(self.status)
        middle.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        middle.addWidget(self.bar)
        self.details = label("", "Muted", wrap=True)
        self.details.setVisible(False)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        middle.addWidget(self.details)
        outer.addLayout(middle, 1)

        self.open_btn = QPushButton("Abrir")
        self.folder_btn = QPushButton("Mostrar na pasta")
        self.remove_btn = QPushButton("✕")
        self.remove_btn.setObjectName("IconButton")
        self.remove_btn.setToolTip("Remover da lista")
        for btn in (self.open_btn, self.folder_btn):
            btn.setVisible(False)
        outer.addWidget(self.open_btn)
        outer.addWidget(self.folder_btn)
        outer.addWidget(self.remove_btn)

        self.remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))
        self.open_btn.clicked.connect(lambda: self.open_requested.emit(self))
        self.folder_btn.clicked.connect(lambda: self.folder_requested.emit(self))

    @property
    def finished(self) -> bool:
        return self.output is not None

    def _bar_state(self, state: str) -> None:
        self.bar.setProperty("state", state)
        repolish(self.bar)

    def reset(self) -> None:
        self.output = None
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self._bar_state("")
        self.status.setText("Pronto para converter")
        self.status.setStyleSheet("")
        self.details.setVisible(False)
        self.open_btn.setVisible(False)
        self.folder_btn.setVisible(False)

    def set_waiting(self) -> None:
        self.reset()
        self.status.setText("Na fila…")
        self.remove_btn.setEnabled(False)

    def set_progress(self, fraction: float | None, message: str) -> None:
        if fraction is None:
            self.bar.setRange(0, 0)  # animação "indeterminada"
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(fraction * 1000))
        self.status.setText(message)

    def set_done(self, output: Path, warnings: list[str]) -> None:
        self.output = output
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self._bar_state("done")
        self.status.setText(f"✓ {output.name}")
        self.status.setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 600;")
        self.status.setToolTip(str(output))
        if warnings:
            self.details.setText("⚠ " + "\n⚠ ".join(warnings))
            self.details.setStyleSheet(f"color: {theme.WARNING};")
            self.details.setVisible(True)
        self.open_btn.setVisible(True)
        self.folder_btn.setVisible(True)
        self.remove_btn.setEnabled(True)

    def set_error(self, message: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self._bar_state("error")
        self.status.setText("Falhou")
        self.status.setStyleSheet(f"color: {theme.DANGER}; font-weight: 600;")
        self.details.setText(message)
        self.details.setStyleSheet(f"color: {theme.DANGER};")
        self.details.setVisible(True)
        self.remove_btn.setEnabled(True)

    def set_cancelled(self) -> None:
        self.reset()
        self.status.setText("Cancelado")
        self.remove_btn.setEnabled(True)


class ModeCard(ClickableFrame):
    """Opção selecionável com título e explicação (ex.: modo Visual/Estrutural)."""

    def __init__(self, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ModeCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(2)
        layout.addWidget(label(title, "SectionTitle"))
        self.text_label = label(text, "Muted", wrap=True)
        layout.addWidget(self.text_label)
        self.set_selected(False)

    def set_text(self, text: str) -> None:
        self.text_label.setText(text)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        repolish(self)
