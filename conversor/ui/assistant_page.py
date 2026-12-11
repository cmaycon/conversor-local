"""Tela do Assistente: chat com a IA local.

A IA (llama.cpp) é iniciada na primeira vez que a tela é aberta e fica
carregada até o programa fechar. Tudo o que envolve a IA ou conversões roda
numa thread separada (AITask); a tela só recebe eventos e desenha.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..ai import server as ai_server
from ..ai.assistant import Assistant, Option, Question
from ..core import Format
from . import icons, theme
from .settings import Settings
from .widgets import FileRow, SheetIcon, dropped_paths, label, lift
from .worker import PdfJob, convert_in_subprocess, pdf_tool_in_subprocess

ACCEPTED = {".pdf", ".docx", ".pptx"}
BUBBLE_WIDTH = 560

SUGGESTIONS = [
    "Converta este arquivo para Word",
    "Junte estes PDFs num só",
    "Coloque o papel timbrado em todas as páginas",
    "O que dá para fazer com este arquivo?",
]


class _Cancelled(Exception):
    pass


class AITask(QThread):
    """Roda uma função da IA fora da tela. ``fn(emit, cancelled)``."""

    event = Signal(str, object)

    def __init__(self, fn: Callable, parent=None) -> None:
        super().__init__(parent)
        self.fn = fn
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def cancelled(self) -> bool:
        return self._cancel

    def _emit(self, kind: str, data) -> None:
        if self._cancel and kind == "text":
            raise _Cancelled()  # interrompe a IA no meio da resposta
        self.event.emit(kind, data)

    def run(self) -> None:
        try:
            self.fn(self._emit, self.cancelled)
        except _Cancelled:
            self.event.emit("stopped", None)
        except ai_server.AIUnavailableError as exc:
            self.event.emit("error", str(exc))
        except Exception as exc:  # não deixa um erro inesperado derrubar o programa
            self.event.emit("error", f"Erro inesperado: {exc}")


# --------------------------------------------------------------------------- #
# Peças do chat
# --------------------------------------------------------------------------- #
def _row(widget: QWidget, mine: bool) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    if mine:
        row.addStretch()
    row.addWidget(widget)
    if not mine:
        row.addStretch()
    return row


class Bubble(QLabel):
    """Balão de mensagem. A largura acompanha o texto, até BUBBLE_WIDTH.

    As respostas da IA aparecem como se estivessem sendo digitadas: o texto que
    chega (ou a mensagem pronta do programa) é revelado aos poucos, com um
    cursor no fim. Negrito e listas escritos pela IA ("**assim**", "- item")
    viram formatação de verdade.
    """

    PADDING_X = 14
    TICK_MS = 16          # ~60 quadros por segundo
    CHASE = 24            # quanto maior, mais devagar alcança um texto longo
    CARET = "▍"

    typing_finished = Signal()

    def __init__(self, text: str = "", mine: bool = False, kind: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.setFont(theme.font(10.5))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        # Texto do usuário é mostrado como veio; o da IA aceita negrito e listas
        self._markdown = not mine and kind != "error"
        self.setTextFormat(Qt.MarkdownText if self._markdown else Qt.PlainText)
        self._bg, self._fg = (theme.ACCENT_TINT, theme.INK) if mine else (theme.PAPER_SOFT, theme.INK)
        if kind == "error":
            self._bg, self._fg = theme.DANGER_TINT, theme.DANGER
        self._paint(self._fg)
        self.streamed = ""   # texto completo que o balão vai mostrar
        self._shown = 0      # quantos caracteres já aparecem
        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._tick)
        if text:
            self.set_final(text)

    def _paint(self, color: str) -> None:
        self.setStyleSheet(
            f"background: {self._bg}; color: {color}; border-radius: 14px;"
            f" padding: 10px {self.PADDING_X}px;"
        )

    def _fit(self, text: str) -> None:
        """Largura pelo texto completo: o balão não fica mudando de largura enquanto digita."""
        metrics = self.fontMetrics()
        longest = max((metrics.horizontalAdvance(line) for line in text.splitlines()), default=0)
        longest += metrics.horizontalAdvance(self.CARET)
        self.setFixedWidth(min(BUBBLE_WIDTH, longest + 2 * self.PADDING_X + 6))

    def _show(self, text: str) -> None:
        if self._markdown:
            # No Markdown, uma quebra de linha sozinha some: vira quebra de verdade
            text = text.replace("\n", "  \n")
        super().setText(text)

    @property
    def typing(self) -> bool:
        return self._timer.isActive()

    def set_final(self, text: str) -> None:
        """Mostra o texto inteiro de uma vez (mensagens do usuário, avisos)."""
        self._timer.stop()
        self._paint(self._fg)
        self.streamed = text
        self._shown = len(text)
        self._fit(text)
        self._show(text)

    def type_to(self, text: str) -> None:
        """Anima até mostrar ``text``. Pode ser chamado de novo enquanto digita."""
        self._paint(self._fg)
        # O que já apareceu e continua igual não é digitado de novo
        same = 0
        limit = min(self._shown, len(text))
        while same < limit and text[same] == self.streamed[same]:
            same += 1
        self._shown = same
        self.streamed = text
        self._fit(text)
        if not self._timer.isActive():
            self._timer.start()
            self._tick()

    def _tick(self) -> None:
        backlog = len(self.streamed) - self._shown
        if backlog <= 0:
            self._timer.stop()
            self._show(self.streamed)
            self.typing_finished.emit()
            return
        # Devagar quando a IA ainda escreve; mais rápido se há muito texto esperando
        self._shown += max(1, backlog // self.CHASE)
        visible = self.streamed[:self._shown]
        if self._markdown and visible.count("**") % 2:
            visible += "**"  # negrito aberto: fecha para não aparecer os asteriscos
        self._show(visible + self.CARET)


class TypingIndicator(QFrame):
    """"A IA está trabalhando": três pontos que ondulam e o que está sendo feito."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("TypingIndicator")
        self.setStyleSheet(
            f"QFrame#TypingIndicator {{ background: {theme.PAPER_SOFT}; border-radius: 14px; }}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        lay.setSpacing(10)
        self.dots = _Dots()
        lay.addWidget(self.dots, 0, Qt.AlignVCenter)
        self.text = label("", "Muted")
        lay.addWidget(self.text)
        self.hide()

    def show_status(self, text: str) -> None:
        self.text.setText(text)
        self.dots.start()
        self.show()

    def stop(self) -> None:
        self.dots.stop()
        self.hide()


class _Dots(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(30, 12)
        self.phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._step)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _step(self) -> None:
        self.phase = (self.phase + 0.04) % 1.0
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        color = QColor(theme.ACCENT)
        for i in range(3):
            # Cada ponto sobe e acende um pouco depois do anterior
            wave = max(0.0, math.sin((self.phase - i * 0.16) * 2 * math.pi))
            color.setAlphaF(0.35 + 0.65 * wave)
            p.setBrush(color)
            p.drawEllipse(QPointF(5 + i * 10, 7 - 2.5 * wave), 3.2, 3.2)


class FileChip(QFrame):
    removed = Signal(object)

    def __init__(self, path: Path, removable: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.setStyleSheet(
            f"FileChip {{ background: {theme.PAPER}; border: 1px solid {theme.LINE};"
            " border-radius: 10px; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 6 if removable else 12, 6)
        lay.setSpacing(8)
        lay.addWidget(SheetIcon(Format.from_path(path), 26))
        name = label(path.name, "FileName")
        name.setToolTip(str(path))
        lay.addWidget(name)
        if removable:
            close = QPushButton()
            close.setObjectName("IconButton")
            close.setIcon(icons.icon("close", theme.INK_FAINT, 14))
            close.setCursor(Qt.PointingHandCursor)
            close.setToolTip("Tirar o anexo")
            close.clicked.connect(lambda: self.removed.emit(self))
            lay.addWidget(close)


class OptionButton(QFrame):
    """Opção de resposta: título, descrição e, na primeira, a marca de recomendada."""

    clicked = Signal()

    def __init__(self, option: Option, recommended: bool, parent=None) -> None:
        super().__init__(parent)
        self.option = option
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("OptionButton")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = label(option.title, "H3")
        top.addWidget(title)
        if recommended:
            tag = QLabel("Recomendado")
            tag.setStyleSheet(
                f"background: {theme.ACCENT}; color: white; border-radius: 8px;"
                " padding: 1px 8px; font-size: 8.5pt; font-weight: 600;"
            )
            top.addWidget(tag)
        top.addStretch()
        lay.addLayout(top)
        if option.description:
            lay.addWidget(label(option.description, "Muted", wrap=True))
        self.set_state("normal")

    def set_state(self, state: str) -> None:
        border, bg = {
            "normal": (theme.LINE, theme.PAPER),
            "chosen": (theme.ACCENT, theme.ACCENT_TINT),
            "disabled": (theme.LINE_SOFT, theme.PAPER),
        }[state]
        self.setStyleSheet(
            f"#OptionButton {{ background: {bg}; border: 1.5px solid {border}; border-radius: 12px; }}"
            f"#OptionButton:hover {{ border-color: {theme.ACCENT if state == 'normal' else border}; }}"
        )
        self.setEnabled(state == "normal")
        if state == "disabled":
            self.setStyleSheet(self.styleSheet() + "QLabel { color: %s; }" % theme.INK_FAINT)

    def mouseReleaseEvent(self, event) -> None:
        if self.isEnabled() and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class QuestionCard(QWidget):
    answered = Signal(object, object)  # Option, Question

    def __init__(self, question: Question, parent=None) -> None:
        super().__init__(parent)
        self.question = question
        self.setMaximumWidth(BUBBLE_WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addLayout(_row(Bubble(question.text), False))
        self.buttons: list[OptionButton] = []
        for i, option in enumerate(question.options):
            btn = OptionButton(option, recommended=(i == 0 and question.kind in ("mode", "pdf")))
            btn.clicked.connect(lambda b=btn: self._choose(b))
            self.buttons.append(btn)
            lay.addWidget(btn)

    def _choose(self, chosen: OptionButton) -> None:
        for btn in self.buttons:
            btn.set_state("chosen" if btn is chosen else "disabled")
        self.answered.emit(chosen.option, self.question)

    def disable(self) -> None:
        for btn in self.buttons:
            if btn.isEnabled():
                btn.set_state("disabled")


# --------------------------------------------------------------------------- #
# Tela
# --------------------------------------------------------------------------- #
class AssistantPage(QWidget):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Desk")
        self.setAcceptDrops(True)
        self.settings = settings
        self.server = ai_server.LlamaServer()
        self.assistant = Assistant(self.server, self._run_conversion, settings.to_options,
                                   run_pdf_tool=self._run_pdf_tool)
        self.task: AITask | None = None
        self.state = "off"  # off | starting | ready | unavailable
        self.attachments: list[Path] = []
        self._bubble: Bubble | None = None   # resposta sendo escrita
        self._last_bubble: Bubble | None = None  # pode continuar digitando depois de pronta
        self._status_text = "Pensando…"
        self._row_widget: FileRow | None = None
        self._open_questions: list[QuestionCard] = []
        self._queued: Callable | None = None  # pedido feito enquanto a IA carregava
        self.idle = True  # nenhuma tarefa rodando e todos os eventos já desenhados

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 36, 40, 28)
        root.setSpacing(16)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("Assistente", "H1"))
        titles.addWidget(label(
            "Anexe arquivos e diga o que precisa: converter, juntar PDFs ou sobrepor um PDF no "
            "outro. A IA analisa os arquivos, pergunta como você quer o resultado e faz o trabalho.",
            "Lead", wrap=True))
        head.addLayout(titles, 1)
        right = QVBoxLayout()
        right.setSpacing(6)
        self.status = label("", "Muted")
        self.status.setAlignment(Qt.AlignRight)
        self.new_btn = QPushButton("Nova conversa")
        self.new_btn.setObjectName("Ghost")
        self.new_btn.setCursor(Qt.PointingHandCursor)
        self.new_btn.clicked.connect(self.new_conversation)
        right.addWidget(self.status)
        right.addWidget(self.new_btn, 0, Qt.AlignRight)
        right.addStretch()
        head.addLayout(right)
        root.addLayout(head)

        chat = QFrame()
        chat.setObjectName("Paper")
        lift(chat, blur=20, alpha=12)
        chat_lay = QVBoxLayout(chat)
        chat_lay.setContentsMargins(0, 0, 0, 0)
        chat_lay.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(24, 22, 24, 12)
        outer.setSpacing(12)
        self.messages = QVBoxLayout()
        self.messages.setContentsMargins(0, 0, 0, 0)
        self.messages.setSpacing(12)
        self.messages.addStretch()
        outer.addLayout(self.messages)
        # Sempre depois da última mensagem: mostra que a IA está trabalhando
        self.indicator = TypingIndicator()
        outer.addLayout(_row(self.indicator, False))
        self.scroll.setWidget(inner)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _a, b: self.scroll.verticalScrollBar().setValue(b))
        chat_lay.addWidget(self.scroll, 1)

        composer = QFrame()
        composer.setStyleSheet(f"QFrame#Composer {{ border-top: 1px solid {theme.LINE_SOFT}; }}")
        composer.setObjectName("Composer")
        comp = QVBoxLayout(composer)
        comp.setContentsMargins(18, 12, 18, 14)
        comp.setSpacing(8)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        self.chips.addStretch()
        comp.addLayout(self.chips)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.attach_btn = QPushButton()
        self.attach_btn.setObjectName("IconButton")
        self.attach_btn.setIcon(icons.icon("upload", theme.INK_SOFT, 20))
        self.attach_btn.setToolTip("Anexar arquivo (PDF, Word ou PowerPoint)")
        self.attach_btn.setCursor(Qt.PointingHandCursor)
        self.attach_btn.clicked.connect(self._choose_files)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Ex.: converta este PowerPoint em Word, ou junte estes PDFs")
        self.field.setMinimumHeight(40)
        self.field.returnPressed.connect(self._send)
        self.send_btn = QPushButton("Enviar")
        self.send_btn.setObjectName("Primary")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self._send)
        self.stop_btn = QPushButton("Parar")
        self.stop_btn.setObjectName("Stop")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.clicked.connect(self._stop)
        self.stop_btn.setVisible(False)
        line.addWidget(self.attach_btn)
        line.addWidget(self.field, 1)
        line.addWidget(self.send_btn)
        line.addWidget(self.stop_btn)
        comp.addLayout(line)
        chat_lay.addWidget(composer)
        root.addWidget(chat, 1)
        self.chat = chat

        # "Solte aqui": aparece por cima do chat enquanto um arquivo é arrastado
        self.drop_overlay = QFrame(self)
        self.drop_overlay.setObjectName("DropOverlay")
        ov = QVBoxLayout(self.drop_overlay)
        ov.setAlignment(Qt.AlignCenter)
        ov.setSpacing(6)
        drop_icon = QLabel()
        drop_icon.setPixmap(icons.pixmap("upload", theme.ACCENT, 40))
        ov.addWidget(drop_icon, 0, Qt.AlignHCenter)
        ov.addWidget(label("Solte aqui para anexar", "DropOverlayText"), 0, Qt.AlignHCenter)
        self.drop_hint = label("", "Muted")
        ov.addWidget(self.drop_hint, 0, Qt.AlignHCenter)
        self.drop_overlay.hide()

        note = QHBoxLayout()
        note.setSpacing(8)
        lock = QLabel()
        lock.setPixmap(icons.pixmap("lock", theme.INK_SOFT, 16))
        note.addWidget(lock)
        note.addWidget(label(
            "A IA roda neste computador, sem internet. Respostas levam alguns segundos.",
            "Muted", wrap=True), 1)
        root.addLayout(note)

        self._welcome()
        if not ai_server.is_available():
            self.state = "unavailable"
        self._refresh()

    # ----------------------------------------------------------- ciclo de vida
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.state == "off":
            self._start_ai()
        self.field.setFocus()

    def _start_ai(self) -> None:
        self.state = "starting"
        self._refresh()

        def start(emit, _cancelled):
            self.server.start()
            self.assistant.warm_up()
            emit("ready", None)

        self._run(start)

    def shutdown(self) -> None:
        """Chamado ao fechar o programa."""
        if self.task is not None and self.task.isRunning():
            self.task.cancel()
            self.task.wait(10000)
        self.server.stop()

    def new_conversation(self) -> None:
        if self._busy():
            return
        self.assistant.reset()
        while self.messages.count() > 1:
            item = self.messages.takeAt(1)
            _delete_layout_item(item)
        self._open_questions = []
        self._bubble = None
        self._last_bubble = None
        self._welcome()

    # ----------------------------------------------------------------- estado
    def _busy(self) -> bool:
        return self.task is not None and self.task.isRunning()

    def _refresh(self) -> None:
        busy = self._busy() and self.state == "ready"
        status = {
            "off": "",
            "starting": "Preparando a IA…",
            "ready": "● IA pronta",
            "unavailable": "IA não instalada",
        }[self.state]
        color = theme.ACCENT if self.state == "ready" else theme.INK_SOFT
        self.status.setText(status)
        self.status.setStyleSheet(f"color: {color};")
        usable = self.state in ("starting", "ready")
        self.field.setEnabled(usable)
        self.attach_btn.setEnabled(usable)
        self.send_btn.setVisible(not busy)
        # Enquanto a IA carrega, dá para mandar uma mensagem: ela fica na fila.
        self.send_btn.setEnabled(self.state == "ready" or (self.state == "starting" and self._queued is None))
        self.stop_btn.setVisible(busy)
        self.new_btn.setEnabled(not busy)
        if hasattr(self, "indicator"):
            self._update_indicator()

    # ------------------------------------------------------------ mensagens
    def _add(self, layout_or_widget) -> None:
        if isinstance(layout_or_widget, QWidget):
            self.messages.addWidget(layout_or_widget)
        else:
            self.messages.addLayout(layout_or_widget)

    def _welcome(self) -> None:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        if self.state == "unavailable" or not ai_server.is_available():
            text = ("A IA local ainda não está instalada neste computador. Para instalar, rode na "
                    "pasta do programa: scripts\\setup_ia.ps1 (baixa o motor e o modelo, cerca de 3 GB, "
                    "uma única vez). Enquanto isso, a tela Converter funciona normalmente.")
            lay.addLayout(_row(Bubble(text), False))
        else:
            lay.addLayout(_row(Bubble(
                "Olá! Anexe um ou mais arquivos PDF, Word ou PowerPoint (clipe ao lado ou arrastando "
                "para cá) e me diga o que você quer. Por exemplo:"), False))
            for text in SUGGESTIONS:
                chip = QPushButton(text)
                chip.setCursor(Qt.PointingHandCursor)
                chip.setStyleSheet(
                    f"QPushButton {{ background: {theme.PAPER}; color: {theme.INK}; border: 1px solid"
                    f" {theme.LINE}; border-radius: 16px; padding: 7px 16px; }}"
                    f"QPushButton:hover {{ border-color: {theme.ACCENT}; color: {theme.ACCENT}; }}"
                )
                chip.clicked.connect(lambda _=False, t=text: self._use_suggestion(t))
                lay.addLayout(_row(chip, False))
        self.welcome = box
        self._add(box)

    def _use_suggestion(self, text: str) -> None:
        self.field.setText(text)
        self.field.setFocus()
        if not self.attachments:
            self._choose_files()

    def _user_message(self, text: str, files: list[Path]) -> None:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for path in files:
            lay.addLayout(_row(FileChip(path, removable=False), True))
        if text:
            lay.addLayout(_row(Bubble(text, mine=True), True))
        self._add(box)

    def _ensure_bubble(self) -> Bubble:
        if self._bubble is None:
            self._bubble = Bubble()
            self._bubble.typing_finished.connect(self._update_indicator)
            self._last_bubble = self._bubble
            self._add(_row(self._bubble, False))
        return self._bubble

    def _set_status(self, text: str) -> None:
        self._status_text = text
        self._update_indicator()

    def _update_indicator(self) -> None:
        """Pontinhos com o que a IA está fazendo, sempre que ela trabalha e nada
        mais na tela mostra isso (um balão sendo digitado ou um cartão com progresso)."""
        waiting = self._busy() or (self.state == "starting" and self._queued is not None)
        typing = self._last_bubble is not None and self._last_bubble.typing
        if waiting and not typing and self._row_widget is None:
            text = "Preparando a IA…" if self.state == "starting" else self._status_text
            self.indicator.show_status(text)
        else:
            self.indicator.stop()

    def _drop_empty_bubble(self) -> None:
        if self._bubble is not None and not self._bubble.streamed:
            self._bubble.hide()
            self._bubble.deleteLater()
        self._bubble = None

    # ----------------------------------------------------------------- anexos
    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Anexar arquivo", "", "Documentos (*.pdf *.docx *.pptx)")
        self._attach([Path(f) for f in files])

    def _attach(self, paths: list[Path]) -> None:
        for path in paths:
            if path.suffix.lower() in ACCEPTED and path not in self.attachments:
                self.attachments.append(path)
                chip = FileChip(path)
                chip.removed.connect(self._remove_chip)
                self.chips.insertWidget(self.chips.count() - 1, chip)
        self.field.setFocus()

    def _remove_chip(self, chip: FileChip) -> None:
        if chip.path in self.attachments:
            self.attachments.remove(chip.path)
        chip.deleteLater()

    def _clear_chips(self) -> None:
        self.attachments = []
        while self.chips.count() > 1:
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def dragEnterEvent(self, event) -> None:
        paths = dropped_paths(event, ACCEPTED)
        if paths and self.state in ("starting", "ready"):
            event.acceptProposedAction()
            n = len(paths)
            self.drop_hint.setText(f"{n} arquivo{'s' if n > 1 else ''}: PDF, Word ou PowerPoint")
            self.drop_overlay.setGeometry(self.chat.geometry())
            self.drop_overlay.show()
            self.drop_overlay.raise_()
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        self.drop_overlay.hide()

    def dropEvent(self, event) -> None:
        self.drop_overlay.hide()
        paths = dropped_paths(event, ACCEPTED)
        if paths:
            event.acceptProposedAction()
            self._attach(paths)

    # ---------------------------------------------------------------- conversa
    def _send(self) -> None:
        text = self.field.text().strip()
        files = list(self.attachments)
        if not text and not files:
            return
        if self._busy() and self.state == "ready":
            return
        if self.welcome is not None:
            self.welcome.hide()
        for card in self._open_questions:
            card.disable()  # mensagem nova: perguntas antigas não valem mais
        self._open_questions = []
        self.field.clear()
        self._clear_chips()
        self._user_message(text, files)

        def talk(emit, cancelled):
            for path in files:
                self.assistant.attach(path)
            self.assistant.send(text, emit, cancelled)

        if self.state == "starting":
            self._queued = talk  # roda assim que a IA terminar de carregar
            self._refresh()
        else:
            self._run(talk)

    def _answer(self, option: Option, question: Question) -> None:
        if self._busy():
            return
        self._open_questions = []
        self._user_message(option.title, [])
        self._run(lambda emit, cancelled: self.assistant.answer(option, question, emit, cancelled))

    def _stop(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def _run(self, fn: Callable) -> None:
        self.idle = False
        self.task = AITask(fn, self)
        self.task.event.connect(self._on_event)
        self.task.finished.connect(self._task_finished)
        self.task.start()
        self._refresh()

    def _run_conversion(self, src: Path, target: Format, options):
        """Chamado pelo Assistente, dentro da thread da tarefa."""
        task = self.task
        out_dir = Path(self.settings.output_dir) if self.settings.output_dir else None
        return convert_in_subprocess(
            src, target, options, out_dir,
            on_progress=lambda f, m: task.event.emit("progress", (f, m)),
            cancelled=task.cancelled,
        )

    def _run_pdf_tool(self, operation: str, files: list[Path], params: dict):
        """Chamado pelo Assistente para juntar/sobrepor, dentro da thread da tarefa."""
        task = self.task
        out_dir = Path(self.settings.output_dir) if self.settings.output_dir else None
        return pdf_tool_in_subprocess(
            PdfJob(operation, files, out_dir, params),
            on_progress=lambda f, m: task.event.emit("progress", (f, m)),
            cancelled=task.cancelled,
        )

    def _task_finished(self) -> None:
        if self.state == "ready" and self._queued is None:
            self._drop_empty_bubble()
        if self._queued is not None and self.state == "ready":
            fn, self._queued = self._queued, None
            self._run(fn)
            return
        self.idle = True
        self._refresh()

    def _on_event(self, kind: str, data) -> None:
        if kind == "ready":
            self.state = "ready"
        elif kind == "thinking":
            self._status_text = "Pensando…"
        elif kind == "status":
            self._status_text = data
        elif kind == "text":
            bubble = self._ensure_bubble()
            bubble.type_to(bubble.streamed + data)
        elif kind == "text_done":
            self._ensure_bubble().type_to(data)
            self._bubble = None
        elif kind == "ask":
            self._drop_empty_bubble()
            card = QuestionCard(data)
            card.answered.connect(self._answer)
            self._open_questions.append(card)
            self._add(_row(card, False))
        elif kind == "converting":
            self._drop_empty_bubble()
            path, _target, what, _engine = data
            row = FileRow(path)
            row.remove_btn.setVisible(False)
            row.setMaximumWidth(BUBBLE_WIDTH)
            row.set_progress(None, f"Convertendo: {what}")
            row.open_requested.connect(lambda r: _open(r.output))
            row.folder_requested.connect(lambda r: _reveal(r.output))
            self._row_widget = row
            self._add(_row(row, False))
        elif kind == "pdf_tool":
            self._drop_empty_bubble()
            path, what = data
            row = FileRow(path)
            row.remove_btn.setVisible(False)
            row.setMaximumWidth(BUBBLE_WIDTH)
            row.name.setText(what)
            row.name.setWordWrap(True)
            row.set_progress(None, "Começando…")
            row.open_requested.connect(lambda r: _open(r.output))
            row.folder_requested.connect(lambda r: _reveal(r.output))
            self._row_widget = row
            self._add(_row(row, False))
        elif kind == "progress" and self._row_widget is not None:
            self._row_widget.set_progress(*data)
        elif kind == "converted" and self._row_widget is not None:
            self._row_widget.set_done(*data)
            self._row_widget = None
        elif kind == "convert_failed":
            if self._row_widget is not None:
                self._row_widget.set_error(data)
                self._row_widget = None
        elif kind == "stopped":
            if self._row_widget is not None:
                self._row_widget.set_cancelled()
                self._row_widget = None
            self._drop_empty_bubble()
            self._add(_row(label("Interrompido.", "Faint"), False))
        elif kind == "error":
            self._drop_empty_bubble()
            if self.state == "starting":
                self.state = "unavailable"
                self._queued = None
            self._add(_row(Bubble(data, kind="error"), False))
        self._refresh()
        self._update_indicator()


def _open(path: Path | None) -> None:
    if path:
        from .pages import open_path

        open_path(path)


def _reveal(path: Path | None) -> None:
    if path:
        from .pages import show_in_folder

        show_in_folder(path)


def _delete_layout_item(item) -> None:
    if item.widget():
        item.widget().deleteLater()
    elif item.layout():
        layout = item.layout()
        while layout.count():
            _delete_layout_item(layout.takeAt(0))
        layout.deleteLater()

