"""Locate and run a separately installed NonLocFEM command-line solver."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

from nonlocgui.i18n import tr

SOLVER_NAME = "NonLocFEM.exe" if sys.platform == "win32" else "NonLocFEM"


def find_solver(explicit: str | Path | None = None, *, saved: str | Path | None = None) -> Path | None:
    """Resolve GUI/CLI choices without requiring a source checkout.

    An explicit path or NONLOCFEM_SOLVER is authoritative even when invalid.
    Keep it visible to the user rather than silently running another binary.
    """
    override = explicit or os.environ.get("NONLOCFEM_SOLVER")
    if override:
        return Path(override).expanduser().absolute()
    if saved and Path(saved).expanduser().is_file():
        return Path(saved).expanduser().absolute()
    if getattr(sys, "frozen", False):
        bundled = Path(sys.executable).parent / SOLVER_NAME
        if bundled.is_file():
            return bundled
    located = shutil.which(SOLVER_NAME)
    return Path(located).absolute() if located else None


def require_solver(program: str | Path | None) -> Path:
    """Check the path and execution permissions before creating a run."""
    if not program:
        raise ValueError(tr("Укажите путь к {name} в разделе «Расчёт».",
                            "Select {name} in the Run panel.", name=SOLVER_NAME))
    path = Path(program).expanduser().absolute()
    if not path.is_file():
        raise FileNotFoundError(tr("Решатель не найден: {path}", "Solver not found: {path}", path=path))
    if sys.platform == "win32" and path.suffix.lower() != ".exe":
        raise ValueError(tr("Выберите Windows-решатель (.exe).", "Select a Windows solver (.exe)."))
    if sys.platform.startswith("linux") and path.suffix.lower() == ".exe":
        raise ValueError(tr("Для Linux и WSL выберите Linux-сборку NonLocFEM.",
                            "Select a Linux build of NonLocFEM on Linux or WSL."))
    if not os.access(path, os.X_OK):
        raise PermissionError(tr("Нет прав на запуск {path}.", "Cannot execute {path}.", path=path))
    return path


def run_solver(config: str | Path, solver: str | Path | None = None, *,
               timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run a saved JSON project in its own directory, raising on a non-zero exit.

    Explicit paths, NONLOCFEM_SOLVER and PATH work without an active Qt application.
    The config controls output names. The combined log is available as stdout.
    """
    path = Path(config).expanduser().absolute()
    if not path.is_file():
        raise FileNotFoundError(path)
    selected = find_solver(solver)
    if selected is None:
        raise FileNotFoundError(tr(
            "Укажите путь к {name} в аргументе solver или в переменной NONLOCFEM_SOLVER.",
            "Pass {name} as solver or set NONLOCFEM_SOLVER.", name=SOLVER_NAME))
    program = require_solver(selected)
    env = os.environ.copy()
    env.setdefault("OMP_NUM_THREADS", "4")
    return subprocess.run(
        [str(program), path.name], cwd=path.parent, env=env, check=True, timeout=timeout,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
    )
