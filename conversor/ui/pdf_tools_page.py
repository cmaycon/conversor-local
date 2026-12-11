"""Tela das ferramentas de PDF: juntar e sobrepor.

Os arquivos ficam numa lista ordenada (setas para subir e descer), cada um
com uma letra (A, B, C…). Ao juntar, a letra é usada na ordem personalizada
das páginas ("A1-3, B, A4-fim"); ao sobrepor, a lista vai de baixo para cima.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import ConversionError, Format
from ..core import pdf_tools
from . import icons, theme
from .settings import Settings
from .widgets import Choice, FileRow, Segmented, SheetPair, Tray, icon_button, label, lift
from .worker import PdfJob, PdfToolWorker


@dataclass(frozen=True)
class PdfTool:
    operation: str
    title: str
    card_text: str
    description: str
    button: str
    verb: str  # usado em "Juntado em arquivo.pdf"

    @property
    def icon(self) -> str:
        """Selo das folhas no cartão e no título: páginas empilhadas ou camadas."""
        return "merge" if self.operation == pdf_tools.MERGE else "layers"


PDF_TOOLS: dict[str, PdfTool] = {
    pdf_tools.MERGE: PdfTool(
        pdf_tools.MERGE, "Juntar PDFs", "Vários PDFs viram um só.",
        "Junte dois ou mais PDFs num arquivo só. Use as setas para mudar a ordem dos arquivos, "
        "intercale as páginas ou escolha exatamente quais páginas entram e em que ordem.",
        "Juntar PDFs", "Juntado em"),
    pdf_tools.OVERLAY: PdfTool(
        pdf_tools.OVERLAY, "Sobrepor PDFs", "Páginas empilhadas numa só.",
        "Coloque um PDF por cima do outro, página com página: a página 1 de cada arquivo vira a "
        "página 1 do resultado, e assim por diante. Bom para aplicar papel timbrado, carimbo, "
        "assinatura ou para preencher um formulário com o texto de outro PDF.",
        "Sobrepor PDFs", "Sobreposto em"),
}


def page_count(path: Path) -> int | None:
    try:
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            return None if doc.needs_pass else doc.page_count
    except Exception:
        return None


class LetterBadge(QLabel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(26, 26)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(
            f"background: {theme.ACCENT_TINT}; color: {theme.ACCENT}; border-radius: 13px;"
            " font-weight: 700;"
        )


class PdfToolPage(QWidget):
    back_requested = Signal()

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Desk")
        self.settings = settings
        self.tool = PDF_TOOLS[pdf_tools.MERGE]
        self.rows: list[FileRow] = []
        self.badges: dict[FileRow, LetterBadge] = {}
        self.counts: dict[Path, int | None] = {}
        self.worker: PdfToolWorker | None = None
        self.result_row: FileRow | None = None
        self.custom_out_dir: Path | None = None
        self.order = pdf_tools.SEQUENCE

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
        self.art = SheetPair(Format.PDF, Format.PDF, 72)
        head.addWidget(self.art)
        title_box = QWidget()
        title_box.setMaximumWidth(700)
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
        self.list_layout.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(self.list_widget)
        left.addWidget(area, 1)
        body.addLayout(left, 1)

        # ----- painel de opções
        panel = QFrame()
        panel.setObjectName("Paper")
        panel.setFixedWidth(340)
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
        self.run_btn = QPushButton("")
        self.run_btn.setObjectName("Primary")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._start)
        footer.addWidget(self.stop_btn)
        footer.addSpacing(8)
        footer.addWidget(self.run_btn)
        root.addLayout(footer)

    # ------------------------------------------------------------- opções
    def _section(self, text: str) -> QLabel:
        lbl = label(text, "FieldLabel")
        lbl.setContentsMargins(0, 8, 0, 0)
        return lbl

    def _build_options(self) -> None:
        lay = self.options
        lay.addWidget(label("Opções", "H2"))

        # Juntar: ordem das páginas
        self.merge_box = QWidget()
        mb = QVBoxLayout(self.merge_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(8)
        mb.addWidget(self._section("Ordem das páginas"))
        self.order_choices = {
            pdf_tools.SEQUENCE: Choice("Um arquivo depois do outro",
                                       "Todas as páginas do A, depois as do B… Na ordem da lista."),
            pdf_tools.INTERLEAVE: Choice("Intercalar as páginas",
                                         "A1, B1, A2, B2… Útil para juntar frentes e versos "
                                         "escaneados separadamente."),
            pdf_tools.CUSTOM: Choice("Escolher as páginas",
                                     "Escreva quais páginas entram e em que ordem."),
        }
        for key, choice in self.order_choices.items():
            choice.clicked.connect(lambda k=key: self._set_order(k))
            mb.addWidget(choice)
        self.custom_field = QLineEdit()
        self.custom_field.setPlaceholderText("Ex.: A1-3, B, A4-fim")
        self.custom_field.textChanged.connect(lambda _t: self._update_preview())
        mb.addWidget(self.custom_field)
        self.custom_help = label(
            "Cada arquivo é uma letra. \"A2-5\" são as páginas 2 a 5 do A; \"B\" é o B inteiro; "
            "\"A4-fim\" vai da 4 até a última; \"B fim-1\" põe o B de trás para frente.",
            "Faint", wrap=True)
        mb.addWidget(self.custom_help)
        lay.addWidget(self.merge_box)

        # Sobrepor: camadas
        self.overlay_box = QWidget()
        ob = QVBoxLayout(self.overlay_box)
        ob.setContentsMargins(0, 0, 0, 0)
        ob.setSpacing(8)
        ob.addWidget(self._section("Camadas"))
        ob.addWidget(label(
            "O primeiro arquivo da lista fica embaixo; cada um dos seguintes vai por cima dele. "
            "Use as setas para mudar quem fica por cima.", "Muted", wrap=True))
        self.repeat_check = QCheckBox("Repetir em todas as páginas os arquivos\nde uma página só")
        self.repeat_check.setChecked(True)
        self.repeat_check.setToolTip("Ex.: um papel timbrado, um carimbo ou uma marca d'água de uma "
                                     "página aparece em todas as páginas do resultado.")
        self.repeat_check.toggled.connect(lambda _c: self._update_preview())
        ob.addWidget(self.repeat_check)
        ob.addWidget(label(
            "Dica: páginas escaneadas são uma imagem que cobre a página toda. Deixe-as embaixo, "
            "senão escondem o que está sob elas.", "Faint", wrap=True))
        lay.addWidget(self.overlay_box)

        self.preview = label("", "Muted", wrap=True)
        self.preview.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(self.preview)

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

    def _set_order(self, order: str) -> None:
        self.order = order
        for key, choice in self.order_choices.items():
            choice.set_selected(key == order)
        custom = order == pdf_tools.CUSTOM
        self.custom_field.setVisible(custom)
        self.custom_help.setVisible(custom)
        if custom:
            if not self.custom_field.text().strip() and self.rows:
                # Ponto de partida: a ordem atual, para o usuário só ajustar
                self.custom_field.setText(", ".join(pdf_tools.letter(i) for i in range(len(self.rows))))
            self.custom_field.setFocus()
        self._update_preview()

    def _show_out_dir(self) -> None:
        custom = self.out_choice.value() == "custom" and self.custom_out_dir is not None
        if custom:
            full = str(self.custom_out_dir)
            self.out_label.setText(self.out_label.fontMetrics().elidedText(full, Qt.ElideMiddle, 240))
            self.out_label.setToolTip(full)
        else:
            self.out_label.setText("Na pasta do primeiro arquivo." if self.tool.operation == pdf_tools.MERGE
                                   else "Na pasta do arquivo com mais páginas.")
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
    def configure(self, operation: str) -> None:
        if self.is_busy():
            return
        self.tool = PDF_TOOLS[operation]
        self.title.setText(self.tool.title)
        self.art.badge = self.tool.icon
        self.art.update()
        self.description.setText(self.tool.description)
        merge = operation == pdf_tools.MERGE
        self.merge_box.setVisible(merge)
        self.overlay_box.setVisible(not merge)
        if self.settings.output_dir:
            self.custom_out_dir = Path(self.settings.output_dir)
            self.out_choice.set_value("custom")
        else:
            self.out_choice.set_value("same")
        self._show_out_dir()
        self._set_order(self.order)
        self._clear_result()
        self._refresh()

    # ------------------------------------------------------------- arquivos
    def add_files(self, paths: list[Path]) -> None:
        if self.is_busy():
            return
        existing = {row.path.resolve() for row in self.rows}
        for path in paths:
            if path.suffix.lower() != ".pdf" or path.resolve() in existing:
                continue
            row = FileRow(path)
            row.remove_requested.connect(self._remove_row)
            up = icon_button("up", "Subir na lista")
            down = icon_button("down", "Descer na lista")
            up.clicked.connect(lambda _=False, r=row: self._move(r, -1))
            down.clicked.connect(lambda _=False, r=row: self._move(r, +1))
            row.actions.insertWidget(0, up)
            row.actions.insertWidget(1, down)
            row.up_btn, row.down_btn = up, down
            badge = LetterBadge()
            row.layout().insertWidget(0, badge, 0, Qt.AlignTop)
            self.badges[row] = badge
            self.counts[path] = page_count(path)
            self.rows.append(row)
            existing.add(path.resolve())
        self._clear_result()
        self._relayout()

    def _move(self, row: FileRow, delta: int) -> None:
        if self.is_busy():
            return
        i = self.rows.index(row)
        j = i + delta
        if 0 <= j < len(self.rows):
            self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
            self._clear_result()
            self._relayout()

    def _remove_row(self, row: FileRow) -> None:
        if self.is_busy():
            return
        self.rows.remove(row)
        self.badges.pop(row, None)
        row.hide()
        row.deleteLater()
        self._clear_result()
        self._relayout()

    def clear_files(self) -> None:
        if self.is_busy():
            return
        for row in self.rows:
            row.hide()
            row.deleteLater()
        self.rows.clear()
        self.badges.clear()
        self.custom_field.clear()
        self._clear_result()
        self._relayout()

    def _relayout(self) -> None:
        """Recoloca as linhas na ordem atual e atualiza letras e setas."""
        for row in self.rows:
            self.list_layout.removeWidget(row)
        for i, row in enumerate(self.rows):
            self.list_layout.insertWidget(i, row)
            self.badges[row].setText(pdf_tools.letter(i))
            self.badges[row].setToolTip(
                f"Arquivo {pdf_tools.letter(i)}" if self.tool.operation == pdf_tools.MERGE
                else ("Camada de baixo" if i == 0 else f"Camada {i + 1} (por cima)"))
            row.up_btn.setEnabled(i > 0)
            row.down_btn.setEnabled(i < len(self.rows) - 1)
        self._refresh()

    def _clear_result(self) -> None:
        if self.result_row is not None:
            self.result_row.hide()
            self.result_row.deleteLater()
            self.result_row = None

    # ------------------------------------------------------------- estado
    def _plan(self) -> tuple[str, bool]:
        """Texto do que vai sair e se dá para executar."""
        n = len(self.rows)
        counts = [self.counts.get(r.path) for r in self.rows]
        if any(c is None for c in counts):
            bad = next(r.path.name for r, c in zip(self.rows, counts) if c is None)
            return f"Não foi possível abrir {bad} (corrompido ou com senha). Tire-o da lista.", False
        if self.tool.operation == pdf_tools.MERGE:
            if self.order == pdf_tools.CUSTOM:
                if n == 0:
                    return "", False
                try:
                    order = pdf_tools.parse_page_order(self.custom_field.text(), counts)
                except ConversionError as exc:
                    return str(exc), False
                total = len(order)
                return (f"Resultado: {total} página" + ("s" if total != 1 else "")
                        + f" ({pdf_tools.describe_order(order)})."), True
            if n < 2:
                return "Adicione pelo menos dois PDFs.", False
            total = sum(counts)
            return f"Resultado: {total} páginas.", True
        if n < 2:
            return "Adicione pelo menos dois PDFs.", False
        repeat = self.repeat_check.isChecked()
        multi = [c for c in counts if not (repeat and c == 1)]
        total = max(multi) if multi else 1
        return (f"Resultado: {total} página" + ("s" if total != 1 else "")
                + f", cada uma com {n} camadas."), True

    def _update_preview(self) -> None:
        text, ok = self._plan()
        self.preview.setText(text)
        warn = not ok and bool(self.rows)
        self.preview.setStyleSheet(f"color: {theme.DANGER if warn else theme.INK_SOFT};")
        busy = self.is_busy()
        self.run_btn.setEnabled(ok and not busy)

    def _refresh(self) -> None:
        n = len(self.rows)
        busy = self.is_busy()
        if self.tool.operation == pdf_tools.OVERLAY and n:
            head = "De baixo para cima"
        else:
            head = "" if n == 0 else f"{n} arquivo" + ("s" if n > 1 else "")
        self.count_label.setText(head)
        self.clear_btn.setVisible(n > 0)
        self.clear_btn.setEnabled(not busy)
        self.tray.set_compact(n > 0)
        self.tray.setEnabled(not busy)
        for row in self.rows:
            row.remove_btn.setEnabled(not busy)
        self.run_btn.setText("Trabalhando…" if busy else self.tool.button)
        self._update_preview()

    # ------------------------------------------------------------- execução
    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _start(self) -> None:
        _text, ok = self._plan()
        if not ok or self.is_busy():
            return
        files = [r.path for r in self.rows]
        out_dir = self.custom_out_dir if self.out_choice.value() == "custom" else None
        params: dict = {}
        if self.tool.operation == pdf_tools.MERGE:
            params = {"order": self.order, "custom_order": self.custom_field.text()}
        else:
            params = {"repeat_single": self.repeat_check.isChecked()}

        self._clear_result()
        row = FileRow(files[0])
        row.remove_btn.setVisible(False)
        row.name.setText(f"{self.tool.title}: {len(files)} arquivos")
        row.open_requested.connect(lambda r: _open(r.output))
        row.folder_requested.connect(lambda r: _reveal(r.output))
        row.set_progress(None, "Preparando…")
        self.list_layout.insertWidget(len(self.rows), row)
        self.result_row = row

        self.worker = PdfToolWorker(PdfJob(self.tool.operation, files, out_dir, params), self)
        self.worker.progress.connect(row.set_progress)
        self.worker.done.connect(lambda out, w: row.set_done(Path(out), w, self.tool.verb))
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._finished)
        self.worker.start()
        self.stop_btn.setVisible(True)
        self._refresh()

    def _failed(self, message: str) -> None:
        if self.result_row is None:
            return
        if self.worker is not None and self.worker.was_cancelled:
            self.result_row.set_cancelled()
            self.result_row.status.setText("Interrompido")
        else:
            self.result_row.set_error(message, "Não foi possível concluir")

    def _cancel(self) -> None:
        if self.worker is not None:
            self.stop_btn.setEnabled(False)
            self.stop_btn.setText("Parando…")
            self.worker.cancel()

    def _finished(self) -> None:
        self.worker = None
        self.stop_btn.setVisible(False)
        self.stop_btn.setEnabled(True)
        self.stop_btn.setText("Parar")
        self._refresh()

    def _go_back(self) -> None:
        if self.is_busy():
            QMessageBox.information(self, "Em andamento", "Espere terminar ou clique em Parar.")
            return
        self.back_requested.emit()


def _open(path: Path | None) -> None:
    if path:
        from .pages import open_path

        open_path(path)


def _reveal(path: Path | None) -> None:
    if path:
        from .pages import show_in_folder

        show_in_folder(path)
