"""Componentes visuais reutilizáveis."""

from __future__ import annotations

import zipfile
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QButtonGroup,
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
from . import icons, theme


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def repolish(widget: QWidget) -> None:
    """Reaplica o QSS depois de mudar uma propriedade dinâmica."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    for child in widget.findChildren(QWidget):
        child.style().unpolish(child)
        child.style().polish(child)


def set_state(widget: QWidget, name: str, value) -> None:
    widget.setProperty(name, value)
    repolish(widget)


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def icon_button(name: str, tooltip: str, color: str = theme.INK_SOFT, size: int = 18) -> QPushButton:
    btn = QPushButton()
    btn.setObjectName("IconButton")
    btn.setIcon(icons.icon(name, color, size))
    btn.setIconSize(QSize(size, size))
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.PointingHandCursor)
    return btn


def lift(widget: QWidget, blur: int = 24, alpha: int = 20) -> None:
    """Sombra discreta, como uma folha apoiada na mesa."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 3)
    effect.setColor(QColor(29, 40, 64, alpha))
    widget.setGraphicsEffect(effect)


def human_size(num: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit in ("bytes", "KB") else f"{num:.1f} {unit}".replace(".", ",")
        num /= 1024
    return ""


def describe_file(path: Path) -> str:
    """Tamanho e, quando dá para saber rápido, número de páginas/slides."""
    parts = [human_size(path.stat().st_size)]
    try:
        fmt = Format.from_path(path)
        if fmt is Format.PDF:
            import pymupdf

            with pymupdf.open(str(path)) as doc:
                n = doc.page_count
            parts.append(f"{n} página" + ("s" if n != 1 else ""))
        elif fmt is Format.PPTX:
            with zipfile.ZipFile(path) as zf:
                n = sum(
                    1 for name in zf.namelist()
                    if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                )
            parts.append(f"{n} slide" + ("s" if n != 1 else ""))
    except Exception:
        pass  # arquivo corrompido: o erro aparece na conversão, com explicação
    return ", ".join(parts)


# --------------------------------------------------------------------------- #
# Folhas de papel desenhadas (a identidade visual do app)
# --------------------------------------------------------------------------- #
def paint_sheet(painter: QPainter, rect: QRectF, fmt: Format, angle: float = 0.0) -> None:
    """Uma folha com a ponta dobrada, conteúdo típico do formato e a etiqueta colorida."""
    painter.save()
    painter.translate(rect.center())
    painter.rotate(angle)
    r = QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height())
    fold = r.width() * 0.26
    radius = max(2.0, r.width() * 0.06)
    color = QColor(theme.FORMAT_COLORS[fmt])

    # sombra
    shadow = QPainterPath()
    shadow.addRoundedRect(r.translated(0, r.height() * 0.025), radius, radius)
    painter.fillPath(shadow, QColor(29, 40, 64, 22))

    # papel com o canto superior direito cortado
    body = QPainterPath()
    body.moveTo(r.left() + radius, r.top())
    body.lineTo(r.right() - fold, r.top())
    body.lineTo(r.right(), r.top() + fold)
    body.lineTo(r.right(), r.bottom() - radius)
    body.quadTo(r.right(), r.bottom(), r.right() - radius, r.bottom())
    body.lineTo(r.left() + radius, r.bottom())
    body.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - radius)
    body.lineTo(r.left(), r.top() + radius)
    body.quadTo(r.left(), r.top(), r.left() + radius, r.top())
    painter.fillPath(body, QColor(theme.PAPER))
    painter.setPen(QPen(QColor(theme.LINE), max(1.0, r.width() * 0.018)))
    painter.drawPath(body)

    # dobra
    dog = QPainterPath()
    dog.moveTo(r.right() - fold, r.top())
    dog.lineTo(r.right() - fold, r.top() + fold * 0.8)
    dog.quadTo(r.right() - fold, r.top() + fold, r.right() - fold * 0.8, r.top() + fold)
    dog.lineTo(r.right(), r.top() + fold)
    dog.closeSubpath()
    painter.fillPath(dog, QColor(theme.FORMAT_TINTS[fmt]))
    painter.drawPath(dog)

    # conteúdo
    pad = r.width() * 0.16
    left = r.left() + pad
    width = r.width() - 2 * pad
    line_h = max(1.5, r.height() * 0.035)
    ink = QColor(theme.LINE)
    painter.setPen(Qt.NoPen)
    top = r.top() + r.height() * 0.24
    if fmt is Format.PPTX:
        # mini slide: título e uma imagem
        painter.setBrush(color.lighter(165))
        painter.drawRoundedRect(QRectF(left, top + line_h * 2.2, width, r.height() * 0.24), 2, 2)
        painter.setBrush(ink)
        painter.drawRoundedRect(QRectF(left, top, width * 0.6, line_h), line_h / 2, line_h / 2)
    else:
        widths = (0.55, 1.0, 0.9, 1.0, 0.7) if fmt is Format.DOCX else (1.0, 0.8, 1.0, 0.6, 0.9)
        painter.setBrush(ink)
        for i, w in enumerate(widths):
            y = top + i * line_h * 2.1
            painter.drawRoundedRect(QRectF(left, y, width * w, line_h), line_h / 2, line_h / 2)

    # etiqueta do formato
    tag_h = r.height() * 0.2
    tag = QRectF(r.left() - r.width() * 0.08, r.bottom() - tag_h - r.height() * 0.1,
                 r.width() * 0.78, tag_h)
    painter.setBrush(color)
    painter.drawRoundedRect(tag, tag_h * 0.22, tag_h * 0.22)
    f = QFont(theme.Fonts.text)
    f.setPixelSize(max(6, int(tag_h * 0.62)))
    f.setWeight(QFont.Bold)
    painter.setFont(f)
    painter.setPen(QColor("white"))
    painter.drawText(tag, Qt.AlignCenter, fmt.value.upper())
    painter.restore()


class SheetIcon(QWidget):
    """Uma folha só (lista de arquivos, títulos de grupo)."""

    def __init__(self, fmt: Format, size: int = 36, parent=None) -> None:
        super().__init__(parent)
        self.fmt = fmt
        self.setFixedSize(int(size * 0.92), size)

    def set_format(self, fmt: Format) -> None:
        self.fmt = fmt
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        paint_sheet(p, QRectF(w * 0.1, h * 0.04, w * 0.82, h * 0.9), self.fmt)


class SheetPair(QWidget):
    """Folha de origem inclinada atrás, folha de destino na frente: a conversão."""

    def __init__(self, src: Format, dst: Format, height: int = 78, badge: str = "arrow", parent=None) -> None:
        super().__init__(parent)
        self.src, self.dst = src, dst
        self.badge = badge  # ícone do selo: "arrow" (converter), "merge", "layers"
        self.setFixedSize(int(height * 1.25), height)

    def set_formats(self, src: Format, dst: Format) -> None:
        self.src, self.dst = src, dst
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        sw, sh = h * 0.6, h * 0.78
        paint_sheet(p, QRectF(h * 0.08, h * 0.06, sw, sh), self.src, angle=-8)
        paint_sheet(p, QRectF(h * 0.52, h * 0.16, sw, sh), self.dst, angle=4)

        # selo com a seta, entre as duas folhas
        c = QPointF(h * 0.6, h * 0.5)
        radius = h * 0.13
        p.setPen(QPen(QColor(theme.PAPER), 2))
        p.setBrush(QColor(theme.ACCENT))
        p.drawEllipse(c, radius, radius)
        p.drawPixmap(
            QRectF(c.x() - radius * 0.62, c.y() - radius * 0.62, radius * 1.24, radius * 1.24).toRect(),
            icons.pixmap(self.badge, "#FFFFFF", int(radius * 2)),
        )


class BrandMark(QWidget):
    """Marca do app: duas folhas sobrepostas na cor de destaque."""

    def __init__(self, size: int = 30, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT).lighter(175))
        p.drawRoundedRect(QRectF(s * 0.08, s * 0.14, s * 0.56, s * 0.72), s * 0.1, s * 0.1)
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(QRectF(s * 0.36, s * 0.06, s * 0.56, s * 0.72), s * 0.1, s * 0.1)
        p.setBrush(QColor("white"))
        for i, w in enumerate((0.34, 0.26, 0.34)):
            p.drawRoundedRect(QRectF(s * 0.47, s * (0.24 + i * 0.13), s * w, s * 0.06), 1.5, 1.5)


# --------------------------------------------------------------------------- #
# Controles
# --------------------------------------------------------------------------- #
class ClickableFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class ToolCard(ClickableFrame):
    def __init__(self, src: Format, dst: Format, title: str, text: str, parent=None,
                 badge: str = "arrow") -> None:
        super().__init__(parent)
        self.setObjectName("ToolCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(220)
        self.setFixedHeight(176)
        self.setAccessibleName(title)
        lift(self, blur=18, alpha=14)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(4)
        lay.addWidget(SheetPair(src, dst, 76, badge), 0, Qt.AlignLeft)
        lay.addSpacing(4)
        lay.addWidget(label(title, "ToolTitle"))
        lay.addWidget(label(text, "ToolText", wrap=True))
        lay.addStretch()


class Segmented(QFrame):
    """Escolha entre poucas opções lado a lado."""

    changed = Signal(object)

    def __init__(self, options: list[tuple[object, str]], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[object, QPushButton] = {}
        for value, text in options:
            btn = QPushButton(text)
            btn.setObjectName("Segment")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, v=value: self.changed.emit(v))
            self.group.addButton(btn)
            self.buttons[value] = btn
            lay.addWidget(btn, 1)

    def value(self):
        return next((v for v, b in self.buttons.items() if b.isChecked()), None)

    def set_value(self, value) -> None:
        if value in self.buttons:
            self.buttons[value].setChecked(True)


class RadioDot(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.selected = False

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(QRectF(1, 1, 16, 16))
            p.setBrush(QColor("white"))
            p.drawEllipse(QRectF(6, 6, 6, 6))
        else:
            p.setPen(QPen(QColor("#B4BCCB"), 1.5))
            p.setBrush(QColor(theme.PAPER))
            p.drawEllipse(QRectF(1.5, 1.5, 15, 15))


class Choice(ClickableFrame):
    """Opção com título, explicação e marcador redondo (ex.: modo Visual/Estrutural)."""

    def __init__(self, title: str, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Choice")
        self.setAccessibleName(title)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)
        self.dot = RadioDot()
        lay.addWidget(self.dot, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "H3"))
        self.text = label(text, "Muted", wrap=True)
        col.addWidget(self.text)
        lay.addLayout(col, 1)

    def set_text(self, text: str) -> None:
        self.text.setText(text)

    def set_selected(self, selected: bool) -> None:
        self.dot.selected = selected
        set_state(self, "selected", selected)
        self.dot.update()


# --------------------------------------------------------------------------- #
# Entrada de arquivos
# --------------------------------------------------------------------------- #
def dropped_paths(event, suffixes: set[str] | None = None) -> list[Path]:
    if not event.mimeData().hasUrls():
        return []
    paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
    paths = [p for p in paths if p.is_file()]
    if suffixes is not None:
        paths = [p for p in paths if p.suffix.lower() in suffixes]
    return paths


class Tray(ClickableFrame):
    """Bandeja para soltar arquivos ou clicar e escolher. Fica compacta quando já há arquivos."""

    files_added = Signal(list)

    def __init__(self, accepted: Format, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Tray")
        self.setAcceptDrops(True)
        self.accepted = accepted

        self.icon = QLabel()
        self.icon.setPixmap(icons.pixmap("upload", theme.ACCENT, 30))
        self.title = label("", "TrayTitle")
        self.hint = label("", "Muted")
        self.button = QPushButton("Escolher arquivos")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self._choose)
        self.clicked.connect(self._choose)

        self.lay = QVBoxLayout(self)
        self._build_large()
        self.set_format(accepted)

    def _clear(self) -> None:
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.layout():
                while item.layout().count():
                    item.layout().takeAt(0)

    def _build_large(self) -> None:
        self._clear()
        self.compact = False
        self.setFixedHeight(190)
        self.lay.setContentsMargins(20, 18, 20, 18)
        self.lay.setSpacing(6)
        self.lay.addStretch()
        for w in (self.icon, self.title, self.hint):
            self.lay.addWidget(w, 0, Qt.AlignHCenter)
        self.lay.addSpacing(6)
        self.lay.addWidget(self.button, 0, Qt.AlignHCenter)
        self.lay.addStretch()
        self.icon.setPixmap(icons.pixmap("upload", theme.ACCENT, 30))
        self.hint.setVisible(True)

    def _build_compact(self) -> None:
        self._clear()
        self.compact = True
        self.setFixedHeight(64)
        self.lay.setContentsMargins(16, 8, 12, 8)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.icon)
        row.addWidget(self.title, 1)
        row.addWidget(self.button)
        self.lay.addLayout(row)
        self.icon.setPixmap(icons.pixmap("upload", theme.ACCENT, 22))
        self.hint.setVisible(False)

    def set_compact(self, compact: bool) -> None:
        if compact != self.compact:
            self._build_compact() if compact else self._build_large()
        self._update_title()

    def set_format(self, fmt: Format) -> None:
        self.accepted = fmt
        self.hint.setText("Você pode adicionar vários de uma vez")
        self._update_title()

    def _update_title(self) -> None:
        if self.compact:
            self.title.setText("Arraste mais arquivos para cá")
            return
        name = {"pdf": "arquivos PDF", "docx": "documentos Word", "pptx": "apresentações PowerPoint"}
        self.title.setText(f"Arraste {name[self.accepted.value]} para cá")

    def _choose(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, f"Escolher arquivos {self.accepted.label}", "",
            f"{self.accepted.label} (*{self.accepted.extension})",
        )
        if files:
            self.files_added.emit([Path(f) for f in files])

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if dropped_paths(event, {self.accepted.extension}):
            event.acceptProposedAction()
            set_state(self, "hover", True)
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        set_state(self, "hover", False)

    def dropEvent(self, event: QDropEvent) -> None:
        set_state(self, "hover", False)
        paths = dropped_paths(event, {self.accepted.extension})
        if paths:
            event.acceptProposedAction()
            self.files_added.emit(paths)


class FileRow(QFrame):
    """Uma linha da lista: folha do formato, nome, situação, progresso e ações."""

    remove_requested = Signal(object)
    open_requested = Signal(object)
    folder_requested = Signal(object)

    def __init__(self, path: Path, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("FileRow")
        self.path = path
        self.output: Path | None = None
        self.failed = False
        self.meta = describe_file(path)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 10, 8, 10)
        outer.setSpacing(12)
        outer.addWidget(SheetIcon(Format.from_path(path), 38), 0, Qt.AlignTop)

        middle = QVBoxLayout()
        middle.setSpacing(5)
        self.name = label(path.name, "FileName")
        self.name.setToolTip(str(path))
        self.name.setMinimumWidth(80)
        self.status = label(self.meta, "FileStatus")
        middle.addWidget(self.name)
        middle.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setVisible(False)
        middle.addWidget(self.bar)
        self.notice = label("", "Notice", wrap=True)
        self.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.notice.setVisible(False)
        middle.addWidget(self.notice)
        outer.addLayout(middle, 1)

        self.open_btn = QPushButton("Abrir")
        self.open_btn.setIcon(icons.icon("open", theme.INK, 16))
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn = icon_button("folder", "Mostrar na pasta")
        self.remove_btn = icon_button("close", "Tirar da lista")
        for btn in (self.open_btn, self.folder_btn):
            btn.setVisible(False)
        actions = QHBoxLayout()
        actions.setSpacing(4)
        self.actions = actions  # telas podem acrescentar botões (ex.: subir/descer)
        actions.addWidget(self.open_btn)
        actions.addWidget(self.folder_btn)
        actions.addWidget(self.remove_btn)
        outer.addLayout(actions)
        outer.setAlignment(actions, Qt.AlignTop)

        self._anim = QPropertyAnimation(self.bar, b"value", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self.remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))
        self.open_btn.clicked.connect(lambda: self.open_requested.emit(self))
        self.folder_btn.clicked.connect(lambda: self.folder_requested.emit(self))

    @property
    def finished(self) -> bool:
        return self.output is not None

    def _state(self, state: str) -> None:
        for widget in (self, self.status, self.bar):
            widget.setProperty("state", state)
        repolish(self)

    def _notice(self, text: str, kind: str) -> None:
        self.notice.setText(text)
        set_state(self.notice, "kind", kind)
        self.notice.setVisible(bool(text))

    def reset(self) -> None:
        self.output = None
        self.failed = False
        self._state("")
        self.status.setText(self.meta)
        self.bar.setVisible(False)
        self._notice("", "warning")
        self.open_btn.setVisible(False)
        self.folder_btn.setVisible(False)
        self.remove_btn.setEnabled(True)

    def set_waiting(self) -> None:
        self.reset()
        self.status.setText("Na fila")
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.remove_btn.setEnabled(False)

    def set_progress(self, fraction: float | None, message: str) -> None:
        self.bar.setVisible(True)
        if fraction is None:
            self._anim.stop()
            self.bar.setRange(0, 0)  # animação "trabalhando"
        else:
            if self.bar.maximum() == 0:
                self.bar.setRange(0, 1000)
            target = int(fraction * 1000)
            if target > self.bar.value():
                self._anim.stop()
                self._anim.setStartValue(self.bar.value())
                self._anim.setEndValue(target)
                self._anim.start()
        self.status.setText(message)

    def set_done(self, output: Path, warnings: list[str], verb: str = "Convertido em") -> None:
        self._anim.stop()
        self.output = output
        self.bar.setVisible(False)
        self._state("done")
        self.status.setText(f"{verb} {output.name}")
        self.status.setToolTip(str(output))
        self._notice("\n".join(warnings), "warning")
        self.open_btn.setVisible(True)
        self.folder_btn.setVisible(True)
        self.remove_btn.setEnabled(True)

    def set_error(self, message: str, title: str = "Não foi possível converter") -> None:
        self._anim.stop()
        self.failed = True
        self.bar.setVisible(False)
        self._state("error")
        self.status.setText(title)
        self._notice(message, "error")
        self.remove_btn.setEnabled(True)

    def set_cancelled(self) -> None:
        self.reset()
        self.status.setText("Conversão interrompida")


class Summary(QFrame):
    """Faixa de resultado ao fim de um lote."""

    open_folder = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Summary")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 8, 8)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.text = label("", "SummaryText")
        self.button = QPushButton("Abrir pasta")
        self.button.setIcon(icons.icon("folder", theme.INK, 16))
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.open_folder)
        lay.addWidget(self.icon)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.button)
        self.setVisible(False)

    def show_result(self, done: int, failed: int, cancelled: bool) -> None:
        if cancelled:
            text = "Conversão interrompida."
            if done == 1:
                text += " 1 arquivo ficou pronto antes disso."
            elif done:
                text += f" {done} arquivos ficaram prontos antes disso."
            kind = "error"
        elif failed:
            text = f"{done} convertido" + ("" if done == 1 else "s") + f", {failed} com erro. Veja o motivo em cada arquivo."
            kind = "error"
        else:
            text = "Pronto! " + ("1 arquivo convertido." if done == 1 else f"{done} arquivos convertidos.")
            kind = ""
        color = theme.DANGER if kind else theme.ACCENT
        self.icon.setPixmap(icons.pixmap("alert" if kind else "check", color, 18))
        self.text.setText(text)
        self.button.setVisible(done > 0)
        set_state(self, "kind", kind)
        self.setVisible(True)
