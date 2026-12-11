"""Execução das conversões e ferramentas de PDF em segundo plano.

Cada lote roda num processo separado: a interface nunca trava (nem com
bibliotecas que seguram o GIL do Python) e "Cancelar" pode encerrar o
processo na hora, sem deixar arquivos pela metade.
"""

from __future__ import annotations

import multiprocessing as mp
import queue
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..core import ConversionError, ConversionOptions, Format


@dataclass
class Job:
    files: list[Path]
    target: Format
    options: ConversionOptions
    out_dir: Path | None = None


def _run_batch(job: Job, events: mp.Queue) -> None:
    """Roda no processo filho."""
    from ..core import convert

    for index, src in enumerate(job.files):
        events.put(("start", index))

        def progress(fraction, message, _i=index):
            events.put(("progress", _i, fraction, message))

        try:
            result = convert(src, job.target, job.options, job.out_dir, progress)
            events.put(("done", index, str(result.output), result.warnings))
        except ConversionError as exc:
            events.put(("error", index, str(exc)))
        except Exception as exc:  # erro inesperado: mostra o essencial
            detail = traceback.format_exc(limit=3)
            events.put(("error", index, f"Erro inesperado: {exc}\n\n{detail}"))
    events.put(("finished",))


def _kill_tree(pid: int) -> None:
    """Encerra o processo e os filhos dele (ex.: soffice.exe do LibreOffice).

    No Windows, matar o pai não mata os filhos automaticamente.
    """
    import psutil

    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for proc in procs:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=5)


def _wait(process, events: mp.Queue, on_progress, cancelled, cancel_message: str) -> tuple[Path, list[str]]:
    """Espera o resultado de um processo que manda ("progress"/"done"/"error")."""
    try:
        while True:
            if cancelled():
                _kill_tree(process.pid)
                raise ConversionError(cancel_message)
            try:
                event = events.get(timeout=0.1)
            except queue.Empty:
                if not process.is_alive():
                    raise ConversionError("O processo foi encerrado inesperadamente.")
                continue
            if event[0] == "progress" and on_progress:
                on_progress(event[2], event[3])
            elif event[0] == "done":
                return Path(event[2]), list(event[3])
            elif event[0] == "error":
                raise ConversionError(event[2])
    finally:
        process.join(5)


def convert_in_subprocess(src: Path, target: Format, options: ConversionOptions,
                          out_dir: Path | None = None, on_progress=None,
                          cancelled=lambda: False) -> tuple[Path, list[str]]:
    """Converte um arquivo num processo separado e espera o resultado.

    Usado pelo Assistente (que já roda numa thread própria). Mesmo isolamento
    da tela Converter: um travamento do conversor não derruba o programa.
    """
    ctx = mp.get_context("spawn")
    events: mp.Queue = ctx.Queue()
    process = ctx.Process(target=_run_batch, args=(Job([src], target, options, out_dir), events), daemon=True)
    process.start()
    return _wait(process, events, on_progress, cancelled, "Conversão cancelada.")


# --------------------------------------------------------------------------- #
# Ferramentas de PDF (juntar, sobrepor): vários arquivos entram, um sai
# --------------------------------------------------------------------------- #
@dataclass
class PdfJob:
    operation: str                      # pdf_tools.MERGE ou pdf_tools.OVERLAY
    files: list[Path]
    out_dir: Path | None = None
    params: dict = field(default_factory=dict)  # order, custom_order, repeat_single


def _run_pdf_tool(job: PdfJob, events: mp.Queue) -> None:
    """Roda no processo filho."""
    from ..core import pdf_tools

    def progress(fraction, message):
        events.put(("progress", 0, fraction, message))

    try:
        result = pdf_tools.run(job.operation, job.files, job.out_dir, progress=progress, **job.params)
        events.put(("done", 0, str(result.output), result.warnings))
    except ConversionError as exc:
        events.put(("error", 0, str(exc)))
    except Exception as exc:
        detail = traceback.format_exc(limit=3)
        events.put(("error", 0, f"Erro inesperado: {exc}\n\n{detail}"))


def pdf_tool_in_subprocess(job: PdfJob, on_progress=None, cancelled=lambda: False) -> tuple[Path, list[str]]:
    """Junta ou sobrepõe PDFs num processo separado e espera o resultado."""
    ctx = mp.get_context("spawn")
    events: mp.Queue = ctx.Queue()
    process = ctx.Process(target=_run_pdf_tool, args=(job, events), daemon=True)
    process.start()
    return _wait(process, events, on_progress, cancelled, "Operação cancelada.")


class PdfToolWorker(QThread):
    """Roda uma ferramenta de PDF sem travar a tela."""

    progress = Signal(object, str)   # fração (float ou None), mensagem
    done = Signal(str, list)         # arquivo gerado, avisos
    failed = Signal(str)             # mensagem (inclui "cancelada")

    def __init__(self, job: PdfJob, parent=None) -> None:
        super().__init__(parent)
        self.job = job
        self._cancel = False
        self.was_cancelled = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            output, warnings = pdf_tool_in_subprocess(
                self.job, lambda f, m: self.progress.emit(f, m), lambda: self._cancel)
        except ConversionError as exc:
            self.was_cancelled = self._cancel
            self.failed.emit(str(exc))
            return
        self.done.emit(str(output), warnings)


class ConversionWorker(QThread):
    started_file = Signal(int)
    progress = Signal(int, object, str)  # índice, fração (float ou None), mensagem
    file_done = Signal(int, str, list)   # índice, arquivo gerado, avisos
    file_failed = Signal(int, str)       # índice, mensagem
    batch_finished = Signal(bool)        # True se foi cancelado

    def __init__(self, job: Job, parent=None) -> None:
        super().__init__(parent)
        self.job = job
        self._cancel = False
        self._process: mp.Process | None = None

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        ctx = mp.get_context("spawn")
        events: mp.Queue = ctx.Queue()
        self._process = ctx.Process(target=_run_batch, args=(self.job, events), daemon=True)
        self._process.start()
        pending = set(range(len(self.job.files)))

        while True:
            if self._cancel:
                _kill_tree(self._process.pid)
                self._process.join(5)
                self.batch_finished.emit(True)
                return
            try:
                event = events.get(timeout=0.1)
            except queue.Empty:
                if not self._process.is_alive():
                    # O processo morreu sem avisar (falta de memória, crash nativo)
                    for index in sorted(pending):
                        self.file_failed.emit(index, "O processo de conversão foi encerrado inesperadamente.")
                    self.batch_finished.emit(False)
                    return
                continue

            kind = event[0]
            if kind == "start":
                self.started_file.emit(event[1])
            elif kind == "progress":
                self.progress.emit(event[1], event[2], event[3])
            elif kind == "done":
                pending.discard(event[1])
                self.file_done.emit(event[1], event[2], event[3])
            elif kind == "error":
                pending.discard(event[1])
                self.file_failed.emit(event[1], event[2])
            elif kind == "finished":
                self._process.join(5)
                self.batch_finished.emit(False)
                return
