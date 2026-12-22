"""Run each calculation in its own directory and stream its console output."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from nonlocgui.i18n import tr


@dataclass(frozen=True)
class Job:
    folder: Path
    label: str
    config: dict


class RunQueue(QObject):
    log = Signal(str)
    started = Signal(int, int, object)
    completed = Signal(object, int)
    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        if not environment.contains("OMP_NUM_THREADS"):
            environment.insert("OMP_NUM_THREADS", "4")
        self._process.setProcessEnvironment(environment)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._complete)
        self._process.errorOccurred.connect(self._error)
        self._jobs = []
        self._index = -1
        self._cancelled = False
        self._program = ""

    @property
    def active(self) -> bool:
        return bool(self._jobs)

    def start(self, program: Path, jobs: list[Job]) -> None:
        if self.active or not jobs:
            raise ValueError(tr("Очередь уже запущена или пуста.", "The queue is already running or is empty."))
        self._program = str(program.resolve())
        self._jobs = jobs
        self._index = -1
        self._cancelled = False
        self._next()

    def cancel(self) -> None:
        if not self.active:
            return
        self._cancelled = True
        self._process.kill()

    def _next(self) -> None:
        self._index += 1
        if self._cancelled or self._index >= len(self._jobs):
            self._jobs = []
            self.finished.emit()
            return
        job = self._jobs[self._index]
        self.started.emit(self._index + 1, len(self._jobs), job)
        self.log.emit(f"\n── {job.label} ──\n{job.folder}\n")
        self._process.setWorkingDirectory(str(job.folder))
        self._process.start(self._program, ["config.json"])

    def _read(self) -> None:
        data = bytes(self._process.readAllStandardOutput())
        if data:
            self.log.emit(data.decode("utf-8", errors="replace"))

    def _complete(self, code: int, status: QProcess.ExitStatus) -> None:
        self._read()
        if not self.active:
            return
        code = code if status == QProcess.ExitStatus.NormalExit else -1
        self.log.emit("\n" + tr("Код завершения: {code}", "Exit code: {code}", code=code) + "\n")
        self.completed.emit(self._jobs[self._index], code)
        QTimer.singleShot(0, self._next)

    def _error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.log.emit(tr("Не удалось запустить солвер: {error}", "Could not start the solver: {error}",
                             error=self._process.errorString()) + "\n")
            self._cancelled = True
            self._complete(-1, QProcess.ExitStatus.CrashExit)
