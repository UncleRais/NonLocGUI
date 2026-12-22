"""Opt-in compatibility checks against a real, separately built NonLocFEM."""

import json
from math import isfinite
import os
from pathlib import Path
from shutil import copytree
import subprocess

import pytest

from nonlocgui import frames, load_examples, load_project, read_result, run_solver, validate_config
from nonlocgui.paths import RESOURCES

pytestmark = [
    pytest.mark.solver,
    pytest.mark.skipif(not os.environ.get("NONLOCFEM_SOLVER"), reason="Set NONLOCFEM_SOLVER to run calculations"),
]


def _solve(path):
    try:
        run = run_solver(path, timeout=90)
    except subprocess.CalledProcessError as error:
        pytest.fail(f"NonLocFEM returned {error.returncode}\n{error.stdout}")
    project = load_project(path)
    output = frames(path.parent, project.config)
    assert output, run.stdout
    result = read_result(output[-1].path)
    assert result.points and result.fields
    for field in result.fields.values():
        assert len(field) == len(result.points)
        assert all(isfinite(value) for value in field)
    return output, result


@pytest.mark.parametrize("example", load_examples(), ids=lambda example: example.directory.name)
def test_demo_project(tmp_path, example):
    folder = copytree(example.directory, tmp_path / "Тест с пробелами")
    output, result = _solve(folder / "config.json")
    assert len(output) == 1
    assert len(load_project(folder).jobs) == 1
    assert "temperature" in result.fields
    if example.directory.name == "01-multilayer":
        assert "flux" in result.fields
        assert min(result.fields["temperature"]) == pytest.approx(293.15)
        assert max(result.fields["temperature"]) == pytest.approx(373.15)
    elif example.directory.name == "02-t-thermoelastic":
        assert {"stress_xx", "strain_yy", "flux_x"} <= result.fields.keys()
        assert max(result.fields["displacement_magnitude"]) > 0
    elif example.directory.name == "03-thermal-protection":
        assert "flux_magnitude" in result.fields
        assert max(result.fields["temperature"]) == pytest.approx(426.07, abs=0.1)


DOCS = RESOURCES / "documents" / "config" / "examples"


@pytest.mark.parametrize("source", sorted(DOCS.glob("*.json")), ids=lambda path: path.stem)
def test_documented_solver_inputs(tmp_path, source: Path):
    path = copytree(DOCS, tmp_path / "docs") / source.name
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    if "time" in config:
        # Keep the initial frame and two physical time steps in the compatibility check.
        config["time"].update(steps_count=2, save_frequency=1)
        path.write_text(json.dumps(config), encoding="utf-8")
    assert not validate_config(load_project(path).config)
    output, result = _solve(path)
    if "time" in config:
        assert [frame.index for frame in output] == [0, 1, 2]
    elif "frequency" in config:
        assert len(output) == len(config["frequency"]["range"])
    else:
        assert len(output) == 1
    if config["task"]["problem"] != "mechanical":
        assert "temperature" in result.fields
    if config["task"]["problem"] != "thermal":
        assert any(key.startswith("displacement") for key in result.fields)
