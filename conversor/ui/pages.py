"""Páginas da janela: Ferramentas, Conversão, Assistente IA e Configurações."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import Engine, Format, Mode, has_modes, uses_engine
from ..core.engines import libreoffice, msoffice
from . import theme
from .settings import Settings
from .widgets import Badge, DropZone, FileRow, ModeCard, ToolCard, label
from .worker import ConversionWorker, Job

TOOLS: list[tuple[Format, Format, str, str]] = [
    (Format.PDF, Format.DOCX, "PDF para Word",
     "Transforme PDFs em documentos editáveis, com tabelas e imagens."),
    (Format.PDF, Format.PPTX, "PDF para PowerPoint",
     "Cada página vira um slide, com o texto editável por cima."),
    (Format.DOCX, Format.PDF, "Word para PDF",
     "Gere PDFs fiéis ao documento original."),
    (Format.PPTX, Format.PDF, "PowerPoint para PDF",
     "Cada slide vira uma página do PDF."),
    (Format.DOCX, Format.PPTX, "Word para PowerPoint",
     "Modo visual (página = slide) ou estrutural (títulos = slides)."),
    (Format.PPTX, Format.DOCX, "PowerPoint para Word",
     "Modo visual (slide = página) ou estrutural (texto editável)."),
]


def _page() -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    page.setObjectName("Page")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(36, 28, 36, 28)
    layout.setSpacing(16)
    return page, layout


def _scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(inner)
    return area


def open_path(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606 - abre com o programa padrão do Windows


def show_in_folder(path: Path) -> None:
    import subprocess

    subprocess.Popen(["explorer", "/select,", str(path)])


# --------------------------------------------------------------------------- #
# Ferramentas
# --------------------------------------------------------------------------- #
class ToolsPage(QScrollArea):
    tool_selected = Signal(object, object)  # origem, destino

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        page, layout = _page()
        layout.addWidget(label("O que você quer converter?", "PageTitle"))
        layout.addWidget(label(
            "Tudo roda no seu computador — nenhum arquivo é enviado para a internet.",
            "PageSubtitle",
        ))
        layout.addSpacing(8)

        grid = QGridLayout()
        grid.setSpacing(16)
        for i, (src, dst, title, text) in enumerate(TOOLS):
            card = ToolCard(src, dst, title, text)
            card.clicked.connect(lambda s=src, d=dst: self.tool_selected.emit(s, d))
            grid.addWidget(card, i // 3, i % 3)
        layout.addLayout(grid)
        layout.addStretch()
        self.setWidget(page)


# --------------------------------------------------------------------------- #
# Conversão
# --------------------------------------------------------------------------- #
class ConvertPage(QWidget):
    back_requested = Signal()
    busy_changed = Signal(bool)

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self.settings = settings
        self.src = Format.PDF
        self.dst = Format.DOCX
        self.rows: list[FileRow] = []
        self.worker: ConversionWorker | None = None
        self.custom_out_dir: Path | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 20, 36, 24)
        root.setSpacing(14)

        # Cabeçalho
        back = QPushButton("← Ferramentas")
        back.setObjectName("Link")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(self._go_back)
        header = QHBoxLayout()
        header.addWidget(back)
        header.addStretch()
        root.addLayout(header)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.src_badge = Badge(Format.PDF)
        self.dst_badge = Badge(Format.DOCX)
        self.title = label("", "PageTitle")
        title_row.addWidget(self.title)
        title_row.addSpacing(8)
        title_row.addWidget(self.src_badge)
        title_row.addWidget(label("→", "Muted"))
        title_row.addWidget(self.dst_badge)
        title_row.addStretch()
        root.addLayout(title_row)

        body = QHBoxLayout()
        body.setSpacing(20)
        root.addLayout(body, 1)

        # Coluna da esquerda: arquivos
        left = QVBoxLayout()
        left.setSpacing(12)
        self.drop = DropZone(Format.PDF)
        self.drop.files_added.connect(self.add_files)
        left.addWidget(self.drop)

        list_header = QHBoxLayout()
        self.count_label = label("Nenhum arquivo", "SectionTitle")
        self.clear_btn = QPushButton("Limpar lista")
        self.clear_btn.setObjectName("Link")
        self.clear_btn.clicked.connect(self.clear_files)
        list_header.addWidget(self.count_label)
        list_header.addStretch()
        list_header.addWidget(self.clear_btn)
        left.addLayout(list_header)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch()
        left.addWidget(_scroll(self.list_widget), 1)
        body.addLayout(left, 3)

        # Coluna da direita: opções
        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setFixedWidth(330)
        self.options_layout = QVBoxLayout(panel)
        self.options_layout.setContentsMargins(18, 18, 18, 18)
        self.options_layout.setSpacing(10)
        self._build_options()
        body.addWidget(panel, 0, Qt.AlignTop)

        # Rodapé
        footer = QHBoxLayout()
        footer.addStretch()
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setObjectName("Danger")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel)
        self.convert_btn = QPushButton("Converter")
        self.convert_btn.setObjectName("Primary")
        self.convert_btn.setCursor(Qt.PointingHandCursor)
        self.convert_btn.clicked.connect(self._start)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.convert_btn)
        root.addLayout(footer)

    # ---------------- opções ----------------
    def _build_options(self) -> None:
        lay = self.options_layout
        lay.addWidget(label("Opções", "SectionTitle"))

        # Modo (Word <-> PowerPoint)
        self.mode_box = QWidget()
        mode_lay = QVBoxLayout(self.mode_box)
        mode_lay.setContentsMargins(0, 0, 0, 0)
        mode_lay.setSpacing(8)
        mode_lay.addWidget(label("Modo de conversão", "Muted"))
        self.visual_card = ModeCard("Visual", "")
        self.structural_card = ModeCard("Estrutural", "")
        self.visual_card.clicked.connect(lambda: self._set_mode(Mode.VISUAL))
        self.structural_card.clicked.connect(lambda: self._set_mode(Mode.STRUCTURAL))
        mode_lay.addWidget(self.visual_card)
        mode_lay.addWidget(self.structural_card)
        lay.addWidget(self.mode_box)
        self.mode = Mode(self.settings.mode)

        # Motor
        self.engine_box = QWidget()
        eng_lay = QVBoxLayout(self.engine_box)
        eng_lay.setContentsMargins(0, 6, 0, 0)
        eng_lay.setSpacing(6)
        eng_lay.addWidget(label("Motor para gerar o PDF", "Muted"))
        self.engine_combo = QComboBox()
        for engine in Engine:
            self.engine_combo.addItem(engine.label, engine.value)
        self.engine_combo.currentIndexChanged.connect(self._update_engine_status)
        eng_lay.addWidget(self.engine_combo)
        self.engine_status = label("", "Muted", wrap=True)
        eng_lay.addWidget(self.engine_status)
        lay.addWidget(self.engine_box)

        # PDF -> PowerPoint
        self.editable_check = QCheckBox("Texto editável sobre a página")
        self.editable_check.setToolTip(
            "Ligado: o texto do PDF vira caixas de texto editáveis.\n"
            "Desligado: cada slide é apenas a imagem da página."
        )
        lay.addWidget(self.editable_check)

        # Saída
        lay.addSpacing(6)
        lay.addWidget(label("Salvar em", "Muted"))
        self.out_same = QRadioButton("Mesma pasta do arquivo original")
        self.out_custom = QRadioButton("Outra pasta…")
        group = QButtonGroup(self)
        group.addButton(self.out_same)
        group.addButton(self.out_custom)
        self.out_custom.toggled.connect(self._on_out_custom)
        self.out_label = label("", "Muted", wrap=True)
        self.out_change = QPushButton("Trocar…")
        self.out_change.setObjectName("Link")
        self.out_change.clicked.connect(self._choose_out_dir)
        out_row = QHBoxLayout()
        out_row.addWidget(self.out_label, 1)
        out_row.addWidget(self.out_change, 0, Qt.AlignTop)
        lay.addWidget(self.out_same)
        lay.addWidget(self.out_custom)
        lay.addLayout(out_row)

    def _mode_texts(self) -> tuple[str, str]:
        if self.src is Format.DOCX:
            return (
                "Cada página do Word vira um slide. Mantém a aparência; texto editável por cima.",
                "Títulos viram slides e parágrafos viram tópicos. Fica fácil de editar.",
            )
        return (
            "Cada slide vira uma página do Word, como imagem. Mantém a aparência.",
            "Títulos, textos, tabelas e imagens viram conteúdo editável no Word.",
        )

    def _set_mode(self, mode: Mode) -> None:
        self.mode = mode
        self.visual_card.set_selected(mode is Mode.VISUAL)
        self.structural_card.set_selected(mode is Mode.STRUCTURAL)
        self._refresh_visibility()

    def _refresh_visibility(self) -> None:
        self.mode_box.setVisible(has_modes(self.src, self.dst))
        self.engine_box.setVisible(uses_engine(self.src, self.dst, self.mode))
        pdf_to_slides = self.dst is Format.PPTX and (
            self.src is Format.PDF or self.mode is Mode.VISUAL
        )
        self.editable_check.setVisible(pdf_to_slides)

    def _update_engine_status(self) -> None:
        engine = Engine(self.engine_combo.currentData())
        if engine is Engine.LIBREOFFICE:
            ok = libreoffice.is_available(self.settings.libreoffice_path)
            text = "LibreOffice encontrado." if ok else (
                "LibreOffice não encontrado. Veja em Configurações ou use o Microsoft Office."
            )
        else:
            ok = msoffice.is_available(self.src if self.src is not Format.PDF else None)
            text = "Microsoft Office encontrado." if ok else "Microsoft Office não está instalado."
        color = theme.SUCCESS if ok else theme.DANGER
        self.engine_status.setText(("● " if ok else "▲ ") + text)
        self.engine_status.setStyleSheet(f"color: {color};")

    def _show_out_dir(self) -> None:
        if self.out_custom.isChecked() and self.custom_out_dir:
            full = str(self.custom_out_dir)
            metrics = self.out_label.fontMetrics()
            self.out_label.setText(metrics.elidedText(full, Qt.ElideMiddle, 220))
            self.out_label.setToolTip(full)
        else:
            self.out_label.setText("")
            self.out_label.setToolTip("")
        self.out_change.setVisible(self.out_custom.isChecked())

    def _choose_out_dir(self) -> bool:
        folder = QFileDialog.getExistingDirectory(self, "Escolher pasta de saída")
        if folder:
            self.custom_out_dir = Path(folder)
            self._show_out_dir()
        return bool(folder)

    def _on_out_custom(self, checked: bool) -> None:
        if checked and self.custom_out_dir is None and not self._choose_out_dir():
            self.out_same.setChecked(True)
            return
        self._show_out_dir()

    # ---------------- configuração da ferramenta ----------------
    def configure(self, src: Format, dst: Format) -> None:
        if self.is_busy():
            return
        if (src, dst) != (self.src, self.dst):
            self.clear_files()
        self.src, self.dst = src, dst
        title = next(t for s, d, t, _ in TOOLS if (s, d) == (src, dst))
        self.title.setText(title)
        for badge, fmt in ((self.src_badge, src), (self.dst_badge, dst)):
            badge.setText(fmt.value.upper())
            badge.setStyleSheet(theme.badge_style(fmt))
        self.drop.set_format(src)

        visual, structural = self._mode_texts()
        self.visual_card.set_text(visual)
        self.structural_card.set_text(structural)

        s = self.settings
        self.engine_combo.setCurrentIndex(self.engine_combo.findData(s.engine))
        self.editable_check.setChecked(s.editable_text)
        if s.output_dir:
            self.custom_out_dir = Path(s.output_dir)
            self.out_custom.setChecked(True)
        else:
            self.out_same.setChecked(True)
        self._show_out_dir()
        self._set_mode(Mode(s.mode))
        self._update_engine_status()
        self._update_buttons()

    # ---------------- lista de arquivos ----------------
    def add_files(self, paths: list[Path]) -> None:
        existing = {row.path.resolve() for row in self.rows}
        for path in paths:
            if path.resolve() in existing or path.suffix.lower() != self.src.extension:
                continue
            row = FileRow(path)
            row.remove_requested.connect(self._remove_row)
            row.open_requested.connect(lambda r: open_path(r.output))
            row.folder_requested.connect(lambda r: show_in_folder(r.output))
            self.list_layout.insertWidget(self.list_layout.count() - 1, row)
            self.rows.append(row)
            existing.add(path.resolve())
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
        self._update_buttons()

    def _update_buttons(self) -> None:
        n = len(self.rows)
        self.count_label.setText(
            "Nenhum arquivo" if n == 0 else f"{n} arquivo" + ("s" if n > 1 else "")
        )
        busy = self.is_busy()
        pending = [r for r in self.rows if not r.finished]
        self.convert_btn.setEnabled(bool(pending) and not busy)
        self.convert_btn.setText(
            "Converter" if len(pending) <= 1 else f"Converter {len(pending)} arquivos"
        )
        self.clear_btn.setEnabled(n > 0 and not busy)
        self.drop.setEnabled(not busy)

    # ---------------- conversão ----------------
    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _current_options(self):
        options = self.settings.to_options()
        options.engine = Engine(self.engine_combo.currentData())
        options.mode = self.mode
        options.editable_text = self.editable_check.isChecked()
        return options

    def _start(self) -> None:
        targets = [r for r in self.rows if not r.finished]
        if not targets:
            return
        options = self._current_options()
        if uses_engine(self.src, self.dst, self.mode):
            if options.engine is Engine.LIBREOFFICE and not libreoffice.is_available(options.libreoffice_path):
                QMessageBox.warning(
                    self, "LibreOffice não encontrado",
                    "Para usar o LibreOffice, coloque o LibreOffice Portable na pasta "
                    "'vendor' do programa ou informe o caminho em Configurações.\n\n"
                    "Você também pode escolher o motor Microsoft Office, se ele estiver instalado.",
                )
                return
            if options.engine is Engine.MSOFFICE and not msoffice.is_available(self.src):
                QMessageBox.warning(self, "Microsoft Office não encontrado",
                                    "O Microsoft Office não está instalado nesta máquina.")
                return

        out_dir = self.custom_out_dir if self.out_custom.isChecked() else None
        self._targets = targets
        for row in targets:
            row.set_waiting()
        # Abrir o processo de conversão leva alguns segundos (carregar bibliotecas)
        targets[0].set_progress(None, "Preparando…")

        self.worker = ConversionWorker(Job([r.path for r in targets], self.dst, options, out_dir), self)
        self.worker.progress.connect(lambda i, f, m: self._targets[i].set_progress(f, m))
        self.worker.started_file.connect(lambda i: self._targets[i].set_progress(None, "Iniciando…"))
        self.worker.file_done.connect(lambda i, out, w: self._targets[i].set_done(Path(out), w))
        self.worker.file_failed.connect(lambda i, msg: self._targets[i].set_error(msg))
        self.worker.batch_finished.connect(self._finished)
        self.worker.start()

        self.cancel_btn.setVisible(True)
        self._update_buttons()
        self.busy_changed.emit(True)

    def _cancel(self) -> None:
        if self.worker is not None:
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("Cancelando…")
            self.worker.cancel()

    def _finished(self, cancelled: bool) -> None:
        if cancelled:
            for row in self._targets:
                if not row.finished and row.status.text() != "Falhou":
                    row.set_cancelled()
        self.worker.wait()
        self.worker = None
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancelar")
        self._update_buttons()
        self.busy_changed.emit(False)

    def _go_back(self) -> None:
        if self.is_busy():
            QMessageBox.information(self, "Conversão em andamento",
                                    "Aguarde a conversão terminar ou clique em Cancelar.")
            return
        self.back_requested.emit()


# --------------------------------------------------------------------------- #
# Assistente IA (etapa 2)
# --------------------------------------------------------------------------- #
class AssistantPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 28)
        root.setSpacing(16)
        root.addWidget(label("Assistente IA", "PageTitle"))
        root.addWidget(label("Em breve — etapa 2 do projeto.", "PageSubtitle"))

        panel = QFrame()
        panel.setObjectName("Panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(10)
        lay.addWidget(label("Como vai funcionar", "SectionTitle"))
        for line in (
            "1. Você anexa o arquivo e escreve o que quer: “transforma esse PDF escaneado num Word”.",
            "2. A IA local entende o pedido e analisa o arquivo (tem texto? é escaneado? tem tabelas?).",
            "3. Arquivos fáceis usam as mesmas ferramentas de conversão desta aba.",
            "4. Arquivos difíceis passam por OCR, análise de layout ou um modelo de visão.",
            "Tudo offline: os modelos rodam no próprio computador, sem internet.",
        ):
            lay.addWidget(label(line, "Muted", wrap=True))
        root.addWidget(panel)
        root.addStretch()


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
        page, root = _page()
        root.addWidget(label("Configurações", "PageTitle"))
        root.addWidget(label("Valores padrão usados em cada conversão.", "PageSubtitle"))

        # Motor
        engine_panel, lay = self._panel("Motor para gerar PDF")
        lay.addWidget(label(
            "Usado em Word → PDF, PowerPoint → PDF e no modo Visual entre Word e PowerPoint.",
            "Muted", wrap=True,
        ))
        self.engine_combo = QComboBox()
        for engine in Engine:
            self.engine_combo.addItem(engine.label, engine.value)
        self.engine_combo.setCurrentIndex(self.engine_combo.findData(settings.engine))
        self.engine_combo.currentIndexChanged.connect(self._save)
        lay.addWidget(self.engine_combo)

        lay.addWidget(label("Caminho do LibreOffice (soffice.exe) — vazio = detectar automaticamente", "Muted", wrap=True))
        path_row = QHBoxLayout()
        self.lo_path = QLineEdit(settings.libreoffice_path)
        self.lo_path.setPlaceholderText("Detectar automaticamente")
        self.lo_path.editingFinished.connect(self._save)
        browse = QPushButton("Procurar…")
        browse.clicked.connect(self._browse_lo)
        path_row.addWidget(self.lo_path, 1)
        path_row.addWidget(browse)
        lay.addLayout(path_row)
        self.lo_status = label("", None, wrap=True)
        self.office_status = label("", None, wrap=True)
        lay.addWidget(self.lo_status)
        lay.addWidget(self.office_status)
        root.addWidget(engine_panel)

        # Word <-> PowerPoint
        mode_panel, lay = self._panel("Word ↔ PowerPoint")
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Visual — mantém a aparência", Mode.VISUAL.value)
        self.mode_combo.addItem("Estrutural — conteúdo editável", Mode.STRUCTURAL.value)
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(settings.mode))
        self.mode_combo.currentIndexChanged.connect(self._save)
        lay.addWidget(label("Modo padrão (pode ser trocado em cada conversão)", "Muted"))
        lay.addWidget(self.mode_combo)
        self.editable = QCheckBox("PDF → PowerPoint: texto editável sobre a página")
        self.editable.setChecked(settings.editable_text)
        self.editable.toggled.connect(self._save)
        lay.addWidget(self.editable)
        root.addWidget(mode_panel)

        # Qualidade e saída
        out_panel, lay = self._panel("Imagens e saída")
        lay.addWidget(label("Qualidade das imagens geradas (fundos de slide, páginas)", "Muted"))
        self.dpi_combo = QComboBox()
        for dpi, text in ((100, "Menor arquivo (100 dpi)"), (150, "Equilibrada (150 dpi)"),
                          (220, "Alta qualidade (220 dpi)")):
            self.dpi_combo.addItem(text, dpi)
        index = self.dpi_combo.findData(settings.image_dpi)
        self.dpi_combo.setCurrentIndex(index if index >= 0 else 1)
        self.dpi_combo.currentIndexChanged.connect(self._save)
        lay.addWidget(self.dpi_combo)

        lay.addWidget(label("Pasta de saída padrão — vazio = mesma pasta do arquivo original", "Muted", wrap=True))
        out_row = QHBoxLayout()
        self.out_dir = QLineEdit(settings.output_dir)
        self.out_dir.setPlaceholderText("Mesma pasta do arquivo original")
        self.out_dir.editingFinished.connect(self._save)
        out_browse = QPushButton("Procurar…")
        out_browse.clicked.connect(self._browse_out)
        out_row.addWidget(self.out_dir, 1)
        out_row.addWidget(out_browse)
        lay.addLayout(out_row)
        root.addWidget(out_panel)

        root.addStretch()
        self.setWidget(page)
        self.refresh_status()

    def _panel(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        panel = QFrame()
        panel.setObjectName("Panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(8)
        lay.addWidget(label(title, "SectionTitle"))
        return panel, lay

    def _browse_lo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Localizar soffice.exe", "", "soffice.exe (soffice.exe)")
        if path:
            self.lo_path.setText(path)
            self._save()

    def _browse_out(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta de saída padrão")
        if folder:
            self.out_dir.setText(folder)
            self._save()

    def refresh_status(self) -> None:
        found = libreoffice.find_soffice(self.lo_path.text().strip())
        if found:
            self.lo_status.setText(f"● LibreOffice: {found}")
            self.lo_status.setStyleSheet(f"color: {theme.SUCCESS};")
        else:
            self.lo_status.setText("▲ LibreOffice não encontrado (coloque o LibreOffice Portable em 'vendor').")
            self.lo_status.setStyleSheet(f"color: {theme.DANGER};")
        if msoffice.is_available():
            self.office_status.setText("● Microsoft Office instalado (Word e PowerPoint).")
            self.office_status.setStyleSheet(f"color: {theme.SUCCESS};")
        else:
            self.office_status.setText("○ Microsoft Office não encontrado.")
            self.office_status.setStyleSheet(f"color: {theme.MUTED};")

    def _save(self) -> None:
        s = self.settings
        s.engine = self.engine_combo.currentData()
        s.libreoffice_path = self.lo_path.text().strip()
        s.mode = self.mode_combo.currentData()
        s.editable_text = self.editable.isChecked()
        s.image_dpi = int(self.dpi_combo.currentData())
        s.output_dir = self.out_dir.text().strip()
        s.save()
        self.refresh_status()
        self.changed.emit()
