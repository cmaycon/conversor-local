"""Páginas da janela: Ferramentas, Conversão, Assistente e Configurações."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import Engine, Format, Mode, has_modes, uses_engine
from ..core.engines import libreoffice, msoffice
from . import icons, theme
from .settings import Settings
from .widgets import (
    Choice,
    FileRow,
    Segmented,
    SheetIcon,
    SheetPair,
    Summary,
    ToolCard,
    Tray,
    dropped_paths,
    label,
    lift,
)
from .worker import ConversionWorker, Job


@dataclass(frozen=True)
class Tool:
    src: Format
    dst: Format
    title: str
    card_text: str
    description: str


TOOLS: list[Tool] = [
    Tool(Format.PDF, Format.DOCX, "PDF para Word",
         "Páginas iguais, com texto editável.",
         "Escolha entre manter a aparência de cada página, com o texto editável por cima, ou "
         "levar o conteúdo para um texto corrido. PDFs escaneados ainda não ficam editáveis."),
    Tool(Format.PDF, Format.PPTX, "PDF para PowerPoint",
         "Cada página vira um slide.",
         "Cada página vira um slide com a mesma aparência, e o texto fica editável por cima."),
    Tool(Format.DOCX, Format.PDF, "Word para PDF",
         "Pronto para enviar ou imprimir.",
         "Gera um PDF fiel ao documento, pronto para enviar ou imprimir."),
    Tool(Format.DOCX, Format.PPTX, "Word para PowerPoint",
         "Páginas ou títulos viram slides.",
         "Escolha entre manter a aparência das páginas ou montar slides a partir dos títulos."),
    Tool(Format.PPTX, Format.PDF, "PowerPoint para PDF",
         "Cada slide vira uma página.",
         "Gera um PDF com um slide por página, pronto para enviar ou imprimir."),
    Tool(Format.PPTX, Format.DOCX, "PowerPoint para Word",
         "Slides viram páginas ou texto.",
         "Escolha entre manter a aparência dos slides, com o texto editável por cima, ou levar "
         "o conteúdo para um texto corrido."),
]

GROUPS = {
    Format.PDF: "Tenho um PDF",
    Format.DOCX: "Tenho um documento Word",
    Format.PPTX: "Tenho uma apresentação",
}


def tool_for(src: Format, dst: Format) -> Tool:
    return next(t for t in TOOLS if (t.src, t.dst) == (src, dst))


def open_path(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606 - abre com o programa padrão do Windows


def show_in_folder(path: Path) -> None:
    if path.is_dir():
        os.startfile(str(path))  # noqa: S606
    else:
        subprocess.Popen(["explorer", "/select,", str(path)])


def _scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(inner)
    return area


def _header(title: str, lead: str) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setSpacing(4)
    box.addWidget(label(title, "H1"))
    box.addWidget(label(lead, "Lead", wrap=True))
    return box


# --------------------------------------------------------------------------- #
# Ferramentas
# --------------------------------------------------------------------------- #
class ToolsPage(QWidget):
    tool_selected = Signal(object, object)          # origem, destino
    files_dropped = Signal(object, object, list)    # origem, destino, arquivos

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Desk")
        self.setAcceptDrops(True)

        inner = QWidget()
        inner.setObjectName("Desk")
        root = QVBoxLayout(inner)
        root.setContentsMargins(40, 36, 40, 32)
        root.setSpacing(28)
        root.addLayout(_header(
            "Converter documentos",
            "Escolha o que você tem e no que quer transformar. "
            "Se preferir, arraste o arquivo direto para esta janela.",
        ))

        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(14)
        for col, (fmt, heading) in enumerate(GROUPS.items()):
            grid.addWidget(label(heading, "H2"), 0, col)
            for row, tool in enumerate(t for t in TOOLS if t.src is fmt):
                card = ToolCard(tool.src, tool.dst, tool.title, tool.card_text)
                card.clicked.connect(lambda t=tool: self.tool_selected.emit(t.src, t.dst))
                grid.addWidget(card, row + 1, col)
            grid.setColumnStretch(col, 1)
        root.addLayout(grid)
        root.addStretch()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(_scroll(inner))

        # Aviso visual enquanto um arquivo é arrastado sobre a janela
        self.overlay = QFrame(self)
        self.overlay.setObjectName("DropOverlay")
        ov = QVBoxLayout(self.overlay)
        ov.setAlignment(Qt.AlignCenter)
        icon = QLabel()
        icon.setPixmap(icons.pixmap("upload", theme.ACCENT, 40))
        ov.addWidget(icon, 0, Qt.AlignHCenter)
        ov.addWidget(label("Solte para escolher a conversão", "DropOverlayText"), 0, Qt.AlignHCenter)
        self.overlay.hide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.overlay.setGeometry(self.rect().adjusted(16, 16, -16, -16))

    def _supported(self, event) -> list[Path]:
        return dropped_paths(event, {f.extension for f in Format})

    def dragEnterEvent(self, event) -> None:
        if self._supported(event):
            event.acceptProposedAction()
            self.overlay.show()
            self.overlay.raise_()
        else:
            event.ignore()

    def dragLeaveEvent(self, _event) -> None:
        self.overlay.hide()

    def dropEvent(self, event) -> None:
        self.overlay.hide()
        paths = self._supported(event)
        if not paths:
            return
        event.acceptProposedAction()
        # Se vierem formatos misturados, usa o mais frequente
        by_format: dict[Format, list[Path]] = {}
        for path in paths:
            by_format.setdefault(Format.from_path(path), []).append(path)
        src = max(by_format, key=lambda f: len(by_format[f]))
        files = by_format[src]

        menu = QMenu(self)
        title = menu.addAction(
            f"{len(files)} arquivo{'s' if len(files) > 1 else ''} {src.label}: converter para"
        )
        title.setEnabled(False)
        menu.addSeparator()
        for tool in (t for t in TOOLS if t.src is src):
            action = menu.addAction(icons.icon("arrow", theme.ACCENT, 16), tool.dst.label)
            action.triggered.connect(lambda _=False, t=tool: self.files_dropped.emit(t.src, t.dst, files))
        menu.exec(QCursor.pos() + QPoint(4, 4))


# --------------------------------------------------------------------------- #
# Conversão
# --------------------------------------------------------------------------- #
class ConvertPage(QWidget):
    back_requested = Signal()
    busy_changed = Signal(bool)

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Desk")
        self.settings = settings
        self.src, self.dst = Format.PDF, Format.DOCX
        self.mode = Mode(settings.mode)
        self.rows: list[FileRow] = []
        self.worker: ConversionWorker | None = None
        self.custom_out_dir: Path | None = None
        self._targets: list[FileRow] = []
        self._last_outputs: list[Path] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 18, 40, 24)
        root.setSpacing(14)

        back = QPushButton("Ferramentas")
        back.setObjectName("Ghost")
        back.setIcon(icons.icon("back", theme.INK_SOFT, 16))
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._go_back)
        root.addWidget(back, 0, Qt.AlignLeft)

        head = QHBoxLayout()
        head.setSpacing(18)
        self.pair = SheetPair(Format.PDF, Format.DOCX, 72)
        head.addWidget(self.pair)
        title_box = QWidget()
        title_box.setMaximumWidth(700)  # linhas curtas são mais fáceis de ler
        titles = QVBoxLayout(title_box)
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(4)
        titles.addStretch()
        self.title = label("", "H1")
        self.description = label("", "Lead", wrap=True)
        titles.addWidget(self.title)
        titles.addWidget(self.description)
        titles.addStretch()
        head.addWidget(title_box, 1)
        head.addStretch()
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(24)
        root.addLayout(body, 1)

        # ----- coluna dos arquivos
        left = QVBoxLayout()
        left.setSpacing(10)
        self.tray = Tray(Format.PDF)
        self.tray.files_added.connect(self.add_files)
        left.addWidget(self.tray)

        list_head = QHBoxLayout()
        self.count_label = label("", "H3")
        self.clear_btn = QPushButton("Limpar lista")
        self.clear_btn.setObjectName("Link")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_files)
        list_head.addWidget(self.count_label)
        list_head.addStretch()
        list_head.addWidget(self.clear_btn)
        left.addLayout(list_head)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(8)
        # O resumo fica logo abaixo do último arquivo; as linhas entram antes dele
        self.summary = Summary()
        self.summary.open_folder.connect(self._open_output_folder)
        self.list_layout.addWidget(self.summary)
        self.list_layout.addStretch()
        left.addWidget(_scroll(self.list_widget), 1)
        body.addLayout(left, 1)

        # ----- painel de opções
        panel = QFrame()
        panel.setObjectName("Paper")
        panel.setFixedWidth(330)
        lift(panel, blur=20, alpha=12)
        self.options = QVBoxLayout(panel)
        self.options.setContentsMargins(20, 20, 20, 20)
        self.options.setSpacing(8)
        self._build_options()
        right = QVBoxLayout()
        right.addWidget(panel)
        right.addStretch()
        body.addLayout(right)

        # ----- rodapé
        footer = QHBoxLayout()
        footer.addStretch()
        self.stop_btn = QPushButton("Parar")
        self.stop_btn.setObjectName("Stop")
        self.stop_btn.setIcon(icons.icon("stop", theme.DANGER, 16))
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self._cancel)
        self.convert_btn = QPushButton("Converter")
        self.convert_btn.setObjectName("Primary")
        self.convert_btn.setCursor(Qt.PointingHandCursor)
        self.convert_btn.clicked.connect(self._start)
        footer.addWidget(self.stop_btn)
        footer.addSpacing(8)
        footer.addWidget(self.convert_btn)
        root.addLayout(footer)

    # ------------------------------------------------------------- opções
    def _section(self, text: str) -> QLabel:
        lbl = label(text, "FieldLabel")
        lbl.setContentsMargins(0, 8, 0, 0)
        return lbl

    def _build_options(self) -> None:
        lay = self.options
        lay.addWidget(label("Opções", "H2"))

        self.mode_box = QWidget()
        mode_lay = QVBoxLayout(self.mode_box)
        mode_lay.setContentsMargins(0, 0, 0, 0)
        mode_lay.setSpacing(8)
        mode_lay.addWidget(self._section("Como converter"))
        self.visual_choice = Choice("Manter a aparência")
        self.structural_choice = Choice("Conteúdo editável")
        self.visual_choice.clicked.connect(lambda: self._set_mode(Mode.VISUAL))
        self.structural_choice.clicked.connect(lambda: self._set_mode(Mode.STRUCTURAL))
        mode_lay.addWidget(self.visual_choice)
        mode_lay.addWidget(self.structural_choice)
        lay.addWidget(self.mode_box)

        self.engine_box = QWidget()
        eng = QVBoxLayout(self.engine_box)
        eng.setContentsMargins(0, 0, 0, 0)
        eng.setSpacing(8)
        eng.addWidget(self._section("Gerar o PDF com"))
        self.engine = Segmented([(Engine.LIBREOFFICE, "LibreOffice"), (Engine.MSOFFICE, "Microsoft Office")])
        self.engine.changed.connect(lambda _v: self._update_engine_status())
        eng.addWidget(self.engine)
        self.engine_status = label("", "Faint", wrap=True)
        eng.addWidget(self.engine_status)
        lay.addWidget(self.engine_box)

        self.text_box = QWidget()
        tb = QVBoxLayout(self.text_box)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(8)
        self.text_title = self._section("Texto nos slides")
        tb.addWidget(self.text_title)
        self.editable_check = QCheckBox("Deixar o texto editável")
        self.editable_check.setToolTip(
            "Ligado: o texto vira caixas de texto que você pode editar.\n"
            "Desligado: cada página é só uma imagem."
        )
        tb.addWidget(self.editable_check)
        lay.addWidget(self.text_box)

        lay.addWidget(self._section("Salvar em"))
        self.out_choice = Segmented([("same", "Junto do original"), ("custom", "Outra pasta")])
        self.out_choice.changed.connect(self._on_out_choice)
        lay.addWidget(self.out_choice)
        out_row = QHBoxLayout()
        out_row.setSpacing(6)
        self.out_label = label("", "Faint")
        self.out_change = QPushButton("Trocar")
        self.out_change.setObjectName("Link")
        self.out_change.setCursor(Qt.PointingHandCursor)
        self.out_change.clicked.connect(self._choose_out_dir)
        out_row.addWidget(self.out_label, 1)
        out_row.addWidget(self.out_change)
        lay.addLayout(out_row)

    def _mode_texts(self) -> tuple[str, str]:
        if self.src is Format.DOCX:
            return ("Cada página do Word vira um slide igualzinho, com o texto editável por cima.",
                    "Os títulos viram slides e os parágrafos viram tópicos. Fácil de editar.")
        if self.src is Format.PDF:
            return ("Cada página fica igual à do PDF, com o texto editável em caixas por cima.",
                    "Texto corrido, com tabelas e imagens. PDFs muito diagramados podem "
                    "sair desalinhados.")
        return ("Cada slide vira uma página do Word igualzinha, com o texto editável por cima.",
                "Títulos, textos, tabelas e imagens viram texto corrido no Word.")

    def _set_mode(self, mode: Mode) -> None:
        self.mode = mode
        self.visual_choice.set_selected(mode is Mode.VISUAL)
        self.structural_choice.set_selected(mode is Mode.STRUCTURAL)
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        self.mode_box.setVisible(has_modes(self.src, self.dst))
        self.engine_box.setVisible(uses_engine(self.src, self.dst, self.mode))
        visual_layout = has_modes(self.src, self.dst) and self.mode is Mode.VISUAL
        self.text_box.setVisible((self.src, self.dst) == (Format.PDF, Format.PPTX) or visual_layout)
        self.text_title.setText("Texto nos slides" if self.dst is Format.PPTX else "Texto nas páginas")

    def _update_engine_status(self) -> None:
        engine = self.engine.value()
        if engine is Engine.LIBREOFFICE:
            ok = libreoffice.is_available(self.settings.libreoffice_path)
            text = "Pronto para usar." if ok else "Não encontrado. Veja em Configurações."
        else:
            ok = msoffice.is_available(self.src if self.src is not Format.PDF else None)
            text = "Usa o Word e o PowerPoint desta máquina." if ok else "Não está instalado nesta máquina."
        self.engine_status.setText(text)
        self.engine_status.setStyleSheet(f"color: {theme.INK_SOFT if ok else theme.DANGER};")

    def _show_out_dir(self) -> None:
        custom = self.out_choice.value() == "custom" and self.custom_out_dir is not None
        if custom:
            full = str(self.custom_out_dir)
            self.out_label.setText(self.out_label.fontMetrics().elidedText(full, Qt.ElideMiddle, 230))
            self.out_label.setToolTip(full)
        else:
            self.out_label.setText("Na mesma pasta de cada arquivo.")
            self.out_label.setToolTip("")
        self.out_change.setVisible(custom)

    def _choose_out_dir(self) -> bool:
        folder = QFileDialog.getExistingDirectory(self, "Escolher onde salvar")
        if folder:
            self.custom_out_dir = Path(folder)
        self._show_out_dir()
        return bool(folder)

    def _on_out_choice(self, value: str) -> None:
        if value == "custom" and self.custom_out_dir is None and not self._choose_out_dir():
            self.out_choice.set_value("same")
        self._show_out_dir()

    # ------------------------------------------------------------- ferramenta
    def configure(self, src: Format, dst: Format) -> None:
        if self.is_busy():
            return
        if (src, dst) != (self.src, self.dst):
            self.clear_files()
        self.src, self.dst = src, dst
        tool = tool_for(src, dst)
        self.title.setText(tool.title)
        self.description.setText(tool.description)
        self.pair.set_formats(src, dst)
        self.tray.set_format(src)

        visual, structural = self._mode_texts()
        self.visual_choice.set_text(visual)
        self.structural_choice.set_text(structural)

        s = self.settings
        self.engine.set_value(Engine(s.engine))
        self.editable_check.setChecked(s.editable_text)
        if s.output_dir:
            self.custom_out_dir = Path(s.output_dir)
            self.out_choice.set_value("custom")
        else:
            self.out_choice.set_value("same")
        self._show_out_dir()
        self._set_mode(Mode(s.mode))
        self._update_engine_status()
        self.summary.setVisible(False)
        self._update_buttons()

    # ------------------------------------------------------------- arquivos
    def add_files(self, paths: list[Path]) -> None:
        if self.is_busy():
            return
        existing = {row.path.resolve() for row in self.rows}
        for path in paths:
            if path.resolve() in existing or path.suffix.lower() != self.src.extension:
                continue
            row = FileRow(path)
            row.remove_requested.connect(self._remove_row)
            row.open_requested.connect(lambda r: open_path(r.output))
            row.folder_requested.connect(lambda r: show_in_folder(r.output))
            self.list_layout.insertWidget(self.list_layout.indexOf(self.summary), row)
            self.rows.append(row)
            existing.add(path.resolve())
        self.summary.setVisible(False)
        self._update_buttons()

    def _remove_row(self, row: FileRow) -> None:
        if self.is_busy():
            return
        self.rows.remove(row)
        row.deleteLater()
        self._update_buttons()

    def clear_files(self) -> None:
        if self.is_busy():
            return
        for row in self.rows:
            row.deleteLater()
        self.rows.clear()
        self.summary.setVisible(False)
        self._update_buttons()

    def _update_buttons(self) -> None:
        n = len(self.rows)
        busy = self.is_busy()
        self.count_label.setText("" if n == 0 else f"{n} arquivo" + ("s" if n > 1 else ""))
        self.clear_btn.setVisible(n > 0)
        self.clear_btn.setEnabled(not busy)
        self.tray.set_compact(n > 0)
        self.tray.setEnabled(not busy)
        pending = [r for r in self.rows if not r.finished]
        self.convert_btn.setEnabled(bool(pending) and not busy)
        if busy:
            self.convert_btn.setText("Convertendo…")
        elif len(pending) > 1:
            self.convert_btn.setText(f"Converter {len(pending)} arquivos")
        else:
            self.convert_btn.setText("Converter")

    # ------------------------------------------------------------- conversão
    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _current_options(self):
        options = self.settings.to_options()
        options.engine = self.engine.value()
        options.mode = self.mode
        options.editable_text = self.editable_check.isChecked()
        return options

    def _engine_ready(self, options) -> bool:
        if not uses_engine(self.src, self.dst, self.mode):
            return True
        if options.engine is Engine.LIBREOFFICE and not libreoffice.is_available(options.libreoffice_path):
            QMessageBox.warning(
                self, "LibreOffice não encontrado",
                "Para gerar o PDF com o LibreOffice, rode scripts\\setup_libreoffice.ps1 ou "
                "informe o caminho do soffice.exe em Configurações.\n\n"
                "Se o Microsoft Office estiver instalado, você também pode escolhê-lo nas opções.",
            )
            return False
        if options.engine is Engine.MSOFFICE and not msoffice.is_available(self.src):
            QMessageBox.warning(self, "Microsoft Office não encontrado",
                                "O Microsoft Office não está instalado nesta máquina. "
                                "Escolha o LibreOffice nas opções.")
            return False
        return True

    def _start(self) -> None:
        targets = [r for r in self.rows if not r.finished]
        options = self._current_options()
        if not targets or not self._engine_ready(options):
            return

        out_dir = self.custom_out_dir if self.out_choice.value() == "custom" else None
        self._targets = targets
        for row in targets:
            row.set_waiting()
        # Abrir o processo de conversão leva alguns segundos (carregar bibliotecas)
        targets[0].set_progress(None, "Preparando…")
        self.summary.setVisible(False)

        self.worker = ConversionWorker(Job([r.path for r in targets], self.dst, options, out_dir), self)
        self.worker.started_file.connect(lambda i: self._targets[i].set_progress(None, "Começando…"))
        self.worker.progress.connect(lambda i, f, m: self._targets[i].set_progress(f, m))
        self.worker.file_done.connect(lambda i, out, w: self._targets[i].set_done(Path(out), w))
        self.worker.file_failed.connect(lambda i, msg: self._targets[i].set_error(msg))
        self.worker.batch_finished.connect(self._finished)
        self.worker.start()

        self.stop_btn.setVisible(True)
        self._update_buttons()
        self.busy_changed.emit(True)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.stop_btn.setEnabled(False)
            self.stop_btn.setText("Parando…")
            self.worker.cancel()

    def _finished(self, cancelled: bool) -> None:
        if cancelled:
            for row in self._targets:
                if not row.finished and not row.failed:
                    row.set_cancelled()
        self.worker.wait()
        self.worker = None
        done = [r for r in self._targets if r.finished]
        failed = [r for r in self._targets if r.failed]
        self._last_outputs = [r.output for r in done]
        self.summary.show_result(len(done), len(failed), cancelled)
        self.stop_btn.setVisible(False)
        self.stop_btn.setEnabled(True)
        self.stop_btn.setText("Parar")
        self._update_buttons()
        self.busy_changed.emit(False)

    def _open_output_folder(self) -> None:
        if not self._last_outputs:
            return
        folders = {p.parent for p in self._last_outputs}
        if len(folders) == 1:
            show_in_folder(self._last_outputs[0] if len(self._last_outputs) == 1 else folders.pop())
        else:
            for folder in folders:
                show_in_folder(folder)

    def _go_back(self) -> None:
        if self.is_busy():
            QMessageBox.information(self, "Conversão em andamento",
                                    "Espere a conversão terminar ou clique em Parar.")
            return
        self.back_requested.emit()


# --------------------------------------------------------------------------- #
# Assistente (etapa 2)
# --------------------------------------------------------------------------- #
class AssistantPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Desk")
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 36, 40, 32)
        root.setSpacing(20)
        root.addLayout(_header(
            "Assistente",
            "Na próxima versão, você vai poder anexar um arquivo e pedir o que quiser com suas "
            "palavras. Tudo continua no seu computador, inclusive a inteligência artificial.",
        ))

        chat = QFrame()
        chat.setObjectName("Paper")
        lift(chat, blur=20, alpha=12)
        lay = QVBoxLayout(chat)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(14)

        def bubble(text: str, mine: bool) -> QHBoxLayout:
            row = QHBoxLayout()
            msg = label(text, None, wrap=True)
            msg.setFixedWidth(360 if mine else 440)
            bg = theme.ACCENT_TINT if mine else theme.PAPER_SOFT
            msg.setStyleSheet(f"background: {bg}; border-radius: 12px; padding: 10px 14px;")
            if mine:
                row.addStretch()
            row.addWidget(msg)
            if not mine:
                row.addStretch()
            return row

        attachment = QHBoxLayout()
        attachment.addStretch()
        attachment.addWidget(SheetIcon(Format.PDF, 34))
        attachment.addWidget(label("contrato-escaneado.pdf", "H3"))
        lay.addLayout(attachment)
        lay.addLayout(bubble("Transforma esse contrato escaneado num Word que eu consiga editar.", True))
        lay.addLayout(bubble(
            "Esse PDF é escaneado: as páginas são imagens, sem texto. Vou ler o texto com OCR "
            "e montar o Word mantendo as cláusulas e a tabela de honorários.", False))
        lay.addStretch()

        composer = QHBoxLayout()
        composer.setSpacing(8)
        attach = QPushButton()
        attach.setObjectName("IconButton")
        attach.setIcon(icons.icon("upload", theme.INK_FAINT, 18))
        field = QLineEdit()
        field.setPlaceholderText("Ex.: junte estes dois PDFs e transforme em PowerPoint")
        send = QPushButton("Enviar")
        send.setObjectName("Primary")
        for w in (attach, field, send):
            w.setEnabled(False)
        composer.addWidget(attach)
        composer.addWidget(field, 1)
        composer.addWidget(send)
        lay.addLayout(composer)
        root.addWidget(chat, 1)

        note = QHBoxLayout()
        note.setSpacing(8)
        lock = QLabel()
        lock.setPixmap(icons.pixmap("lock", theme.INK_SOFT, 16))
        note.addWidget(lock)
        note.addWidget(label(
            "Exemplo de como vai funcionar. Os modelos de IA rodam na própria máquina, sem internet.",
            "Muted", wrap=True), 1)
        root.addLayout(note)


# --------------------------------------------------------------------------- #
# Configurações
# --------------------------------------------------------------------------- #
class SettingsPage(QScrollArea):
    changed = Signal()

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.settings = settings

        page = QWidget()
        page.setObjectName("Desk")
        root = QVBoxLayout(page)
        root.setContentsMargins(40, 36, 40, 32)
        root.setSpacing(18)
        root.addLayout(_header(
            "Configurações",
            "Valores usados ao abrir cada ferramenta. Dá para mudar em cada conversão também.",
        ))

        # PDF
        panel, lay = self._panel("Gerar PDF", "Usado em Word para PDF, PowerPoint para PDF e quando a "
                                 "conversão entre Word e PowerPoint mantém a aparência.")
        self.engine = Segmented([(Engine.LIBREOFFICE, "LibreOffice"), (Engine.MSOFFICE, "Microsoft Office")])
        self.engine.set_value(Engine(settings.engine))
        self.engine.changed.connect(lambda _v: self._save())
        self.engine.setMaximumWidth(380)
        lay.addWidget(self.engine)
        self.lo_status = self._status_row()
        self.office_status = self._status_row()
        lay.addLayout(self.lo_status[0])
        lay.addLayout(self.office_status[0])
        lay.addWidget(label("Local do LibreOffice (soffice.exe)", "FieldLabel"))
        path_row = QHBoxLayout()
        self.lo_path = QLineEdit(settings.libreoffice_path)
        self.lo_path.setPlaceholderText("Procurar automaticamente")
        self.lo_path.editingFinished.connect(self._save)
        browse = QPushButton("Procurar")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self._browse_lo)
        path_row.addWidget(self.lo_path, 1)
        path_row.addWidget(browse)
        lay.addLayout(path_row)
        root.addWidget(panel)

        # Word <-> PowerPoint
        panel, lay = self._panel("Entre Word e PowerPoint", "Como converter quando não há uma escolha na hora.")
        self.mode = Segmented([(Mode.VISUAL, "Manter a aparência"), (Mode.STRUCTURAL, "Conteúdo editável")])
        self.mode.set_value(Mode(settings.mode))
        self.mode.changed.connect(lambda _v: self._save())
        self.mode.setMaximumWidth(380)
        lay.addWidget(self.mode)
        self.editable = QCheckBox("Ao manter a aparência, deixar o texto editável")
        self.editable.setChecked(settings.editable_text)
        self.editable.toggled.connect(self._save)
        lay.addWidget(self.editable)
        root.addWidget(panel)

        # Imagens e saída
        panel, lay = self._panel("Imagens e pasta de saída", "Qualidade das imagens de páginas e "
                                 "fundos de slide. Mais qualidade gera arquivos maiores.")
        self.dpi = Segmented([(100, "Leve"), (150, "Equilibrada"), (220, "Alta")])
        self.dpi.set_value(settings.image_dpi if settings.image_dpi in (100, 150, 220) else 150)
        self.dpi.changed.connect(lambda _v: self._save())
        self.dpi.setMaximumWidth(380)
        lay.addWidget(self.dpi)
        lay.addWidget(label("Pasta de saída", "FieldLabel"))
        out_row = QHBoxLayout()
        self.out_dir = QLineEdit(settings.output_dir)
        self.out_dir.setPlaceholderText("Na mesma pasta de cada arquivo")
        self.out_dir.editingFinished.connect(self._save)
        out_browse = QPushButton("Escolher")
        out_browse.setCursor(Qt.PointingHandCursor)
        out_browse.clicked.connect(self._browse_out)
        out_row.addWidget(self.out_dir, 1)
        out_row.addWidget(out_browse)
        lay.addLayout(out_row)
        root.addWidget(panel)

        root.addStretch()
        self.setWidget(page)
        self.refresh_status()

    def _panel(self, title: str, text: str) -> tuple[QFrame, QVBoxLayout]:
        panel = QFrame()
        panel.setObjectName("Paper")
        panel.setMaximumWidth(760)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(10)
        lay.addWidget(label(title, "H2"))
        lay.addWidget(label(text, "Muted", wrap=True))
        lay.addSpacing(2)
        return panel, lay

    def _status_row(self) -> tuple[QHBoxLayout, QLabel, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)
        icon, text = QLabel(), label("", "Muted", wrap=True)
        row.addWidget(icon)
        row.addWidget(text, 1)
        return row, icon, text

    def _set_status(self, status, ok: bool, text: str) -> None:
        _row, icon, lbl = status
        icon.setPixmap(icons.pixmap("check" if ok else "alert", theme.ACCENT if ok else theme.WARNING, 16))
        lbl.setText(text)

    def _browse_lo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Localizar soffice.exe", "", "soffice.exe (soffice.exe)")
        if path:
            self.lo_path.setText(path)
            self._save()

    def _browse_out(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta de saída")
        if folder:
            self.out_dir.setText(folder)
            self._save()

    def refresh_status(self) -> None:
        found = libreoffice.find_soffice(self.lo_path.text().strip())
        if found:
            self._set_status(self.lo_status, True, f"LibreOffice encontrado em {found.parent.parent}")
        else:
            self._set_status(self.lo_status, False,
                             "LibreOffice não encontrado. Rode scripts\\setup_libreoffice.ps1 "
                             "para colocá-lo na pasta do programa.")
        if msoffice.is_available():
            self._set_status(self.office_status, True, "Microsoft Office instalado nesta máquina.")
        else:
            self._set_status(self.office_status, False, "Microsoft Office não está instalado nesta máquina.")

    def _save(self) -> None:
        s = self.settings
        s.engine = self.engine.value().value
        s.libreoffice_path = self.lo_path.text().strip()
        s.mode = self.mode.value().value
        s.editable_text = self.editable.isChecked()
        s.image_dpi = int(self.dpi.value())
        s.output_dir = self.out_dir.text().strip()
        s.save()
        self.refresh_status()
        self.changed.emit()
