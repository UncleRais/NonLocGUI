from copy import deepcopy

import pytest

from nonlocgui.i18n import language, set_language
from nonlocgui.paths import RESOURCES
from nonlocgui.geometry.mesh import Mesh2D
from nonlocgui.core.model import new_config, validate_config
from nonlocgui.core.project import load_project
from nonlocgui.core.validation import check_project


@pytest.fixture(autouse=True)
def english_report():
    previous = language()
    set_language("en")
    yield
    set_language(previous)


def _checks(config, mesh=None, **options):
    return {item.title: item for item in check_project(config, mesh, **options)}


def test_starter_values_distinct_from_explicit_and_solver_defaults():
    seeded = new_config(1, "thermal", "stationary")
    config = deepcopy(seeded)
    config["boundaries"]["right"]["temperature"] = 450

    checks = _checks(config, seeded_defaults=seeded)
    boundaries = checks["Boundary conditions"]
    assert boundaries.status == "configured"
    assert boundaries.has_defaults
    assert "Left · Temperature, K · 300 (GUI starter value)" in boundaries.details
    assert "Right · Temperature, K · 450 (set)" in boundaries.details
    assert "Segment 1 · local model, p₁ = 1 (default)" in checks["Materials and nonlocality"].details
    assert _checks(config)["Boundary conditions"].status == "configured"


def test_invalid_mesh_and_boundary_report_preserve_solver_validation_errors():
    config = new_config(1, "thermal", "stationary")
    config["materials"][0]["length"] = -1
    del config["boundaries"]["right"]

    checks = _checks(config)
    assert checks["Mesh"].status == "error"
    assert checks["Boundary conditions"].status == "error"
    assert all(any(message in row.details for row in checks.values()) for message in validate_config(config))


def test_two_dimensional_mesh_and_natural_mechanical_components():
    mesh = Mesh2D(
        points=[(0, 0), (1, 0), (0, 1)],
        cells=[(0, 1, 2)],
        boundaries={"bottom": [(0, 1)], "side": [(1, 2), (2, 0)]},
        labels={"bottom": "Base", "side": "Side"},
    )
    config = new_config(2, "mechanical", "stationary")
    config["materials"]["DEFAULT"] = {"physical": {"young_modulus": 100, "poissons_ratio": 0.3}}
    config["boundaries"]["bottom"] = [{"displacement": 0}, None]

    checks = _checks(config, mesh)
    assert checks["Mesh"].status == "configured"
    assert checks["Boundary conditions"].details == (
        "Base · x · Displacement, m · 0 (set)",
        "Base · y · zero traction (default)",
        "Side · free boundary, zero traction (default)",
    )
    seeded = {"boundaries": {"bottom": [{"displacement": 0}, None]}}
    assert "Base · x · Displacement, m · 0 (GUI starter value)" in _checks(
        config, mesh, seeded_defaults=seeded)["Boundary conditions"].details
    assert _checks(config, mesh, geometry_pending=True)["Mesh"].status == "error"
    assert _checks(config)["Mesh"].status == "error"


def test_time_requires_a_step_and_uses_default_save_frequency():
    config = new_config(2, "thermal", "time_dependent")
    del config["time"]["time_step"]
    del config["time"]["save_frequency"]

    time = _checks(config)["Time"]
    assert time.status == "error"
    assert "time.time_step must be positive." in time.details
    assert "Save every Nth step · 1 (default)" in time.details


@pytest.mark.parametrize(("dimension", "precision"), ((1, "6"), (2, "17 (CSV), 6 (VTK)")))
def test_output_precision_defaults_match_solver(dimension, precision):
    config = new_config(dimension, "thermal", "stationary")
    del config["save"]["precision"]
    output = _checks(config)["Saving results"]
    assert output.status == "default"
    assert output.details == (f"Text output precision · {precision} (default)",)


@pytest.mark.parametrize("folder", ("01-multilayer", "02-t-thermoelastic", "03-thermal-protection"))
def test_bundled_examples_have_no_errors(folder):
    project = load_project(RESOURCES / "examples" / folder)
    assert all(item.status != "error" for item in check_project(project.config, project.mesh))
