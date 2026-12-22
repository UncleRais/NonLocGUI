"""Public package, CLI and external solver discovery in an isolated profile."""

from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import sys

import pytest

from nonlocgui import MaterialCatalog, __version__, find_solver, load_examples, run_solver
from nonlocgui.cli import main
from nonlocgui.solver.executable import SOLVER_NAME, require_solver


def test_import_and_load_examples_without_qt_or_the_source_tree(tmp_path):
    script = """
import sys
import nonlocgui
assert len(nonlocgui.load_examples()) >= 3
assert 'PySide6' not in sys.modules
assert 'nonloccfg' not in sys.modules
"""
    subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path, check=True, timeout=30)


def test_cli_version(capsys):
    assert __version__ == version("nonlocgui")
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"nonlocgui {version('nonlocgui')}"


def test_cli_forwards_solver_and_project(monkeypatch, tmp_path):
    from nonlocgui import app

    def launch(*, solver, project):
        assert solver == tmp_path / SOLVER_NAME
        assert project == load_examples()[0].directory
        return 42

    monkeypatch.setattr(app, "main", launch)
    assert main(["--solver", str(tmp_path / SOLVER_NAME), str(load_examples()[0].directory)]) == 42


def test_bundled_and_personal_materials_use_separate_locations(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    catalog = MaterialCatalog.default()
    assert catalog.is_builtin("Steel")
    catalog.save_personal("Test sample", {"conductivity": 17})
    assert MaterialCatalog.default().get("Test sample") == {"conductivity": 17}
    assert (tmp_path / "NonLocFEM" / "NonLocFEM GUI" / "personal_materials.json").is_file()


def test_solver_priority_and_invalid_overrides(tmp_path, monkeypatch):
    folder = tmp_path / "solver path"
    folder.mkdir()
    on_path = folder / SOLVER_NAME
    on_path.touch(mode=0o755)
    bundled = tmp_path / SOLVER_NAME
    bundled.touch(mode=0o755)
    saved = tmp_path / "saved" / SOLVER_NAME
    saved.parent.mkdir()
    saved.touch(mode=0o755)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "NonLocGUI.exe"))
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("NONLOCFEM_SOLVER", str(tmp_path / "bad-env"))

    assert find_solver("bad-cli", saved=saved) == Path("bad-cli").absolute()
    assert find_solver(saved=saved) == tmp_path / "bad-env"
    with pytest.raises(FileNotFoundError):
        require_solver(find_solver(saved=saved))
    monkeypatch.delenv("NONLOCFEM_SOLVER")
    assert find_solver(saved=saved) == saved
    assert find_solver(saved=tmp_path / "moved") == bundled
    monkeypatch.setattr(sys, "frozen", False)
    assert find_solver() == on_path
    monkeypatch.setenv("PATH", "")
    assert find_solver() is None
    with pytest.raises(FileNotFoundError, match="NONLOCFEM_SOLVER"):
        run_solver(load_examples()[0].directory / "config.json")


def test_missing_input_or_wrong_platform_fails_before_launch(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_solver(tmp_path / "missing.json", sys.executable)
    with pytest.raises(ValueError):
        require_solver(None)
    if os.name == "nt" or sys.platform.startswith("linux"):
        invalid = tmp_path / ("NonLocFEM" if os.name == "nt" else "NonLocFEM.exe")
        invalid.touch(mode=0o755)
        with pytest.raises(ValueError):
            require_solver(invalid)
    if os.name == "posix":
        invalid = tmp_path / "cannot-execute"
        invalid.touch(mode=0o600)
        with pytest.raises(PermissionError):
            require_solver(invalid)
