"""Exercise the platform launcher without installing packages or opening a window."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from nonlocgui import __version__


ROOT = Path(__file__).resolve().parents[1]
LAUNCHERS = ["windows_run.bat"] if sys.platform == "win32" else ["linux_run.sh", "run.sh"]


@pytest.mark.parametrize("filename", LAUNCHERS)
def test_launch_from_another_directory(tmp_path, filename):
    # Reuse the test interpreter in a small copy, including spaces in the project path.
    checkout = tmp_path / "Проект GUI"
    checkout.mkdir()
    for name in {*LAUNCHERS, "pyproject.toml", "tools/launch.py"}:
        (checkout / name).parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / name, checkout / name)
    shutil.copytree(ROOT / "src/nonlocgui", checkout / "src/nonlocgui",
                    ignore=shutil.ignore_patterns("__pycache__"))
    environment = os.environ.copy()
    environment.update(PIP_NO_INDEX="1", VIRTUAL_ENV=sys.prefix, HOME=str(tmp_path))
    environment["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    launcher = checkout / filename
    command = [str(launcher)] if sys.platform == "win32" else ["bash", str(launcher)]
    result = subprocess.run(
        [*command, "--version"], cwd=tmp_path, env=environment, timeout=30,
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert result.stdout.strip() == f"nonlocgui {__version__}"
