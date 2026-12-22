"""Regression checks for the desktop workbench."""

import json
import os
import sys
from time import monotonic
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QPalette, QShortcutEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton, QVBoxLayout, QWidget

from nonlocgui.materials.material_catalog import MaterialCatalog
from nonlocgui import app, frames, load_examples, read_result
from nonlocgui.widgets.examples import ExamplesWindow
from nonlocgui.geometry.mesh import Mesh2D
from nonlocgui.geometry.mesh_page import MeshPage
from nonlocgui.core.model import build_config, build_study, new_config
from nonlocgui.core.project import load_project
from nonlocgui.widgets.theme import DEFAULT_THEME, THEMES
from nonlocgui.widgets.welcome import WelcomeOverlay
from nonlocgui.widgets.controls import InWindowComboBox
from .test_gui_help import browser_value


@pytest.fixture(scope="module")
def qt_app():
    instance = QApplication.instance() or QApplication([])
    app.configure_application(instance)
    return instance


@pytest.fixture(autouse=True)
def isolated_profile(tmp_path, monkeypatch):
    """Keep the real desktop preferences and the user's material catalogue untouched."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings"))
    monkeypatch.setattr(app, "_database", lambda: MaterialCatalog(tmp_path / "builtin.json", tmp_path / "personal.json"))


def test_long_dropdown_stays_in_window_and_dismisses(qt_app):
    window = QWidget()
    layout = QVBoxLayout(window)
    outside = QPushButton("Outside")
    combo = InWindowComboBox()
    combo.addItems([f"Frame {i}" for i in range(150)])
    layout.addWidget(outside)
    layout.addStretch()
    layout.addWidget(combo)
    window.resize(320, 240)
    window.show()
    qt_app.processEvents()

    QTest.mouseClick(combo, Qt.MouseButton.LeftButton, pos=combo.rect().center())
    popup = combo._popup
    assert popup.isVisible()
    assert not popup.isWindow()
    assert window.rect().contains(popup.geometry())
    assert popup.verticalScrollBar().maximum() > 0
    row_height = popup.sizeHintForRow(0)
    rows, remainder = divmod(popup.viewport().height(), row_height)
    assert rows >= 4 and remainder == 0
    QTest.keyClick(popup, Qt.Key.Key_End)
    assert popup.visualRect(combo.model().index(149, 0)).bottom() == popup.viewport().height() - 1
    QTest.keyClick(popup, Qt.Key.Key_Return)
    assert combo.currentIndex() == 149
    assert not popup.isVisible()

    combo.showPopup()
    assert popup.isVisible()
    QTest.mouseClick(outside, Qt.MouseButton.LeftButton, pos=outside.rect().center())
    assert not popup.isVisible()
    combo.showPopup()
    window.close()
    qt_app.processEvents()
    assert not popup.isVisible()
    assert popup not in QApplication.topLevelWidgets()


def test_mesh_order_defaults_follow_element_and_remain_implicit(qt_app):
    page = MeshPage()
    config = new_config(1, "thermal", "stationary")
    config["mesh"] = {"element_order": "quadratic"}
    page.set_project(config)
    assert page.order.currentData() == 2
    assert page.quadrature.currentData() is None
    assert page.quadrature.currentText().endswith("(2)")
    assert config["mesh"] == {"element_order": "quadratic"}

    page.order.setCurrentIndex(page.order.findData(3))
    assert page.quadrature.currentText().endswith("(3)")
    assert config["mesh"] == {"element_order": 3}
    page.order.setCurrentIndex(0)
    assert page.quadrature.currentText().endswith("(1)")
    assert config["mesh"] == {}


def test_open_run_restores_frames_log_and_left_navigation(qt_app, tmp_path, monkeypatch):
    folder = tmp_path / "run"
    folder.mkdir()
    config = new_config(1, "thermal", "time_dependent")
    config["save"] = {"folder": ".", "csv": "solution"}
    config["time"].update(time_step=0.25, steps_count=80, save_frequency=1)
    path = folder / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    (folder / "solver.log").write_text("Saved solver output\n", encoding="utf-8")
    for step in range(81):
        (folder / f"{step}solution.csv").write_text(f"x,temperature,flux\n0,{step},0\n1,1,0\n", encoding="utf-8")

    window = app.MainWindow()
    try:
        window.show()
        window._open_project(path)
        qt_app.processEvents()
        assert window.navigation.currentRow() == window.RESULTS
        assert window.views.currentWidget() is window.results
        assert window.results.frame.count() == 81
        assert not window.queue.active
        assert "Saved solver output" in window.console.toPlainText()
        assert window.results.controls.mapTo(window, QPoint()).x() < window.results.mapTo(window, QPoint()).x()

        frame = window.results.frame
        frame.setCurrentIndex(frame.findData(40))
        window.language_actions["en"].trigger()
        assert window.settings_menu.title() == "Settings"
        assert window.navigation.currentItem().text() == "Results"
        assert frame.currentData() == 40
        assert frame.currentText().startswith("Step 40")
        assert window.settings.value("language") == "en"
        window.language_actions["ru"].trigger()
        assert frame.currentText().startswith("Шаг 40")

        window.navigation.setCurrentRow(window.RUN)
        qt_app.processEvents()
        assert window.log_panel.isVisible()
        assert window.log_panel.mapTo(window, QPoint()).y() > window.views.mapTo(window, QPoint()).y()
        assert window.log_panel.mapTo(window, QPoint()).x() > window.navigation.mapTo(window, QPoint()).x()
        assert window.log_title.indent() > 0
        assert window.statusBar().isAncestorOf(window.progress)
        assert window.progress.isVisible() and window.progress.text() == "100%"
    finally:
        window.close()


def test_open_run_folder_starts_in_configured_output_directory(qt_app, tmp_path, monkeypatch):
    run_root = tmp_path / "runs"
    run_root.mkdir()
    window = app.MainWindow()
    opened = []

    def get_directory(parent, title, start):
        opened.append(start)
        return ""

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", get_directory)
    try:
        window.output.setText(str(run_root))
        window.results.open_button.click()
        assert opened == [str(run_root.resolve())]
    finally:
        window.close()


def test_welcome_blocks_shortcuts_until_fade_finishes(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    try:
        window.show()
        qt_app.processEvents()
        config = window.config
        overlay = WelcomeOverlay(window)
        overlay._animation.setCurrentTime(overlay._animation.duration())
        assert overlay.isVisible() and overlay._progress == 1
        assert overlay.continue_button.text() == "Продолжить"
        assert overlay.geometry() == window.rect() and not overlay._background.isNull()

        new_project = window.file_actions[0][0]
        qt_app.sendEvent(new_project, QShortcutEvent(new_project.shortcut()))
        assert window.config is config
        QTest.keyClick(overlay.continue_button, Qt.Key.Key_Return)
        overlay._animation.setCurrentTime(overlay._animation.duration() // 2)
        assert 0 < overlay._progress < 1 and overlay.isVisible()
        overlay._animation.setCurrentTime(overlay._animation.duration())
        qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert window.findChild(WelcomeOverlay) is None

        qt_app.sendEvent(new_project, QShortcutEvent(new_project.shortcut()))
        assert window.config is not config
    finally:
        window.close()


def test_examples_have_diagrams_and_loadable_solver_projects(qt_app):
    examples = load_examples()
    assert len(examples) >= 3
    dialog = ExamplesWindow(examples, None)
    try:
        for index, example in enumerate(examples):
            dialog.items.setCurrentRow(index)
            assert dialog.items.currentItem().text().startswith(f"{index + 1}. ")
            assert dialog.materials.text() and not dialog.diagram.pixmap().isNull()
            project = load_project(example.directory)
            mesh = project.mesh
            exported = build_config(project.config, region_names=mesh.regions if mesh else None,
                                    boundary_names=mesh.boundaries if mesh else None)
            assert exported["task"]["analysis_type"] == "stationary"
    finally:
        dialog.close()


def test_calculate_example_loads_project_and_launches_single_run(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    solver = Path(sys.executable)
    window.solver.setText(str(solver))
    window.output.setText(str(tmp_path / "runs"))
    window.run_kind.setCurrentIndex(window.run_kind.findData("study"))
    launched = []
    monkeypatch.setattr(window.queue, "start", lambda _, jobs: launched.extend(jobs))

    def calculate():
        dialog = qt_app.activeModalWidget()
        if isinstance(dialog, ExamplesWindow):
            dialog.items.setCurrentRow(1)
            dialog.run_button.click()

    try:
        window.show()
        QTimer.singleShot(0, calculate)
        window.examples_action.trigger()
        job, = launched
        assert window.navigation.currentRow() == window.RUN
        assert window.run_kind.currentData() is None
        assert job.config["task"]["problem"] == "thermomechanical"
        assert job.label == load_examples()[1].title
        assert (job.folder.parent / "mesh.su2").is_file()
        assert json.loads((job.folder / "run.json").read_text(encoding="utf-8"))["study"] is False
    finally:
        window.close()


def test_validate_button_shows_project_sections_and_default_origins(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    seen = []

    def inspect(dialog):
        report = {}
        for label in dialog.findChildren(app.QLabel):
            if name := label.objectName():
                report.setdefault(name, []).append(label.text())
        seen.append(report)

    monkeypatch.setattr(app.ValidationDialog, "exec", inspect)
    try:
        window.validate_button.click()
        report = seen[-1]
        assert set(report["validationStatus"]) == {"✓"}
        assert "Сетка (по умолчанию)" in report["validationHeading"]
        assert report["validationReady"] == ["Постановка готова к расчету"]
        assert "validationError" not in report

        length = window.mesh_page.segments.item(0, 0)
        length.setText("2")
        length.setText("1")
        window.mesh_page._add_segment()
        checks = app.check_project(window.config, seeded_defaults=window._seeded_defaults)
        mesh = next(check for check in checks if check.title == "Сетка")
        assert "Сегмент 1 · Длина, м · 1.0 (задано)" in mesh.details
        assert "Сегмент 2 · Длина, м · 1.0 (стартовое значение GUI)" in mesh.details

        example = app.load_examples()[0]
        assert window._open_project(example.directory)
        window.validate_button.click()
        report = seen[-1]
        assert set(report["validationStatus"]) == {"✓"}
        assert "Граничные условия" in report["validationHeading"]
        assert "validationReady" in report

        window.config["materials"][0]["physical"].clear()
        window.validate_button.click()
        report = seen[-1]
        assert "✕" in report["validationStatus"]
        assert "validationReady" not in report
        assert "conductivity" in report["validationError"][0]
        assert "(задано)" not in report["validationError"][0]
    finally:
        window.close()


def test_study_uses_fractional_local_weights_and_inherits_material_radius(qt_app):
    config = new_config(1, "thermal", "stationary")
    page = app.StudyParameters()
    page.set_project(config, None)
    page.axes["p1"].setText("0.25, 0.5, 1")
    with pytest.raises(ValueError, match=r"p₁ = 0\.25.*nonlocal_radius"):
        build_study(config, 0, page.selections())

    config["materials"][0]["model"] = {"local_weight": 1, "nonlocal_radius": 0.2}
    inherited = build_study(config, 0, page.selections())
    page.axes["r1"].setText("0.4")
    overridden = build_study(config, 0, page.selections())
    for jobs, radius in ((inherited, 0.2), (overridden, 0.4)):
        assert [job.config["materials"][0]["model"] for job in jobs] == [
            {"local_weight": weight, "nonlocal_radius": radius} for weight in (0.25, 0.5, 1)
        ]


def test_run_replaces_1d_study_with_2d_single_result(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    launches = []
    monkeypatch.setattr(window.queue, "start", lambda _, jobs: launches.append(jobs))
    solver = Path(sys.executable)
    window.solver.setText(str(solver))
    window.output.setText(str(tmp_path / "runs"))
    window.study.axes["p1"].setText("0.25, 0.5, 1")
    window.study.axes["r1"].setText("0.2")
    try:
        window.show()
        window.navigation.setCurrentRow(window.RUN)
        qt_app.processEvents()
        assert window.run_kind.currentText() == "По умолчанию (единичный)"
        assert window.navigation.count() == 5
        assert window.study.isHidden()
        window.run_kind.setCurrentIndex(window.run_kind.findData("study"))
        qt_app.processEvents()
        assert window.study.isVisible()
        assert window.study.mapTo(window, QPoint()).y() < window.solver.mapTo(window, QPoint()).y()
        window.run_button.click()
        study, = launches
        assert len(study) == 3
        for job in study:
            assert json.loads((job.folder / "run.json").read_text(encoding="utf-8"))["study"] is True
            (job.folder / "solution.csv").write_text("x,temperature\n0,300\n1,400\n", encoding="utf-8")
            window._job_completed(job, 0)
        window._queue_finished()
        assert len(window.results.chart.series) == 3
        assert window.navigation.currentRow() == window.RESULTS

        dimension = window.mode_controls["dimension"]
        dimension.setCurrentIndex(dimension.findData(2))
        assert window.run_kind.currentData() is None
        assert window.study.isHidden()
        window.mesh = Mesh2D(points=[(0, 0), (1, 0), (0, 1)], cells=[(0, 1, 2)], regions={"body": [0]})
        window.config["materials"]["body"] = {"physical": {"conductivity": 1}}
        window._bind_project()
        window.run_button.click()
        job, = launches[-1]
        assert window.results.runs == []
        assert json.loads((job.folder / "run.json").read_text(encoding="utf-8"))["study"] is False
        (job.folder / "solution.vtk").write_text(
            "# vtk DataFile Version 2.0\nHeat\nASCII\nDATASET UNSTRUCTURED_GRID\n"
            "POINTS 3 double\n0 0 0\n1 0 0\n0 1 0\nCELLS 1 4\n3 0 1 2\nCELL_TYPES 1\n5\n"
            "POINT_DATA 3\nSCALARS temperature double 1\nLOOKUP_TABLE default\n300 350 400\n",
            encoding="ascii",
        )
        window._job_completed(job, 0)
        window._queue_finished()
        assert window.results.runs == [job]
        assert window.results.views.currentWidget() is window.results.map_view
        assert window.results.colorbar.scale.low == 300 and window.results.colorbar.scale.high == 400
        assert window.navigation.currentRow() == window.RESULTS
    finally:
        window.close()


def test_theme_menu_switches_palettes_without_resetting_project(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    try:
        window.navigation.setCurrentRow(window.MESH)
        config = window.config
        assert window.windowTitle() == "NonLocGUI"
        assert {"light", "dark"} <= set(window.theme_actions)
        assert len(window.theme_actions) >= 7
        surfaces = set()
        for code, _, _ in THEMES:
            window.theme_actions[code].trigger()
            assert window.settings.value("theme") == code or code == DEFAULT_THEME
            assert window.theme_actions[code].isChecked()
            assert window.config is config and window.navigation.currentRow() == window.MESH
            surfaces.add(qt_app.palette().color(QPalette.ColorRole.Window).name())
        assert len(surfaces) == len(THEMES)
    finally:
        window.theme_actions[DEFAULT_THEME].trigger()
        window.close()


def test_unsupported_mode_stays_selected_until_warning_closes(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    controls = window.mode_controls
    config = window.config
    warnings = []

    def warning(parent, title, message):
        warnings.append((controls["dimension"].currentData(), controls["analysis_type"].currentData(), message))
        assert parent is window
        assert window.config is config
        assert window.config["task"] == {"dimension": 1, "analysis_type": "stationary", "problem": "thermal"}

    monkeypatch.setattr(QMessageBox, "warning", warning)
    try:
        for key, unsupported, previous in (("analysis_type", "time_harmonic", "stationary"), ("dimension", 3, 1)):
            selector = controls[key]
            selector.setCurrentIndex(selector.findData(unsupported))
            assert selector.currentData() == previous
        message = "Данный режим расчета не поддерживается программным комплексом NonLocFEM"
        assert warnings == [(1, "time_harmonic", message), (3, "stationary", message)]
        assert window.config is config

        controls["problem"].setCurrentIndex(controls["problem"].findData("mechanical"))
        controls["analysis_type"].setCurrentIndex(controls["analysis_type"].findData("time_harmonic"))
        assert window.config["task"] == {"dimension": 1, "analysis_type": "time_harmonic", "problem": "mechanical"}
    finally:
        window.close()


def test_help_menu_opens_guide_and_closes_with_workbench(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()
    try:
        window.show()
        qt_app.processEvents()
        menu = window.menuBar()
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(window.help_action).center())
        assert window._help.isVisible()
        browser_value(window._help.browser, expected="Руководство пользователя")
        window.language_actions["en"].trigger()
        browser_value(window._help.browser, expected="User guide")
    finally:
        window.close()
    assert not window._help.isVisible()


def test_mouse_selects_modes_regions_and_boundaries(qt_app, tmp_path, monkeypatch):
    window = app.MainWindow()

    def click(widget, point):
        # Use the platform window so Qt dispatches to the actual target widget.
        QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, pos=widget.mapTo(window, point))
        qt_app.processEvents()

    def choose(combo, row):
        click(combo, combo.rect().center())
        popup = combo._popup
        assert popup.isVisible()
        item = combo.model().index(row, 0)
        popup.scrollTo(item)
        qt_app.processEvents()
        click(popup.viewport(), popup.visualRect(item).center())
        assert combo.currentIndex() == row
        assert not popup.isVisible()

    try:
        window.show()
        qt_app.processEvents()
        target = (2, "thermal", "stationary")
        dimension = window.mode_controls["dimension"]
        choose(dimension, dimension.findData(2))
        task = window.config["task"]
        assert (task["dimension"], task["problem"], task["analysis_type"]) == target

        window.mesh = Mesh2D(
            points=[(0, 0), (1, 0), (1, 1), (0, 1)],
            cells=[(0, 1, 2), (0, 2, 3)],
            regions={"body_a": [0], "body_b": [1]},
            boundaries={"edge_a": [(0, 1)], "edge_b": [(2, 3)]},
        )
        window._bind_project()
        window._open_material("body_a")
        qt_app.processEvents()
        regions = window.assignments.material_selector
        choose(regions, regions.findData("body_b"))
        assert window.mesh_page.selected_group == "body_b"

        window.assignments.tabs.setCurrentIndex(1)
        qt_app.processEvents()
        assert window.mesh_page.selected_group == "edge_a"
        boundaries = window.assignments.boundary_selector
        choose(boundaries, boundaries.findData("edge_b"))
        assert window.mesh_page.selected_group == "edge_b"
    finally:
        window.close()


def test_missing_solver_and_empty_output_are_reported(qt_app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: errors.append(message))
    window = app.MainWindow(solver=tmp_path / "missing")
    try:
        window.output.setText(str(tmp_path / "runs"))
        window.run_button.click()
        assert len(errors) == 1 and "missing" in errors[0]
        assert not window.queue.active and not (tmp_path / "runs").exists()
        window._job_completed(app.Job(tmp_path, "empty", window.config), 0)
        assert window._successes == 0 and window._failures == 1
        assert not window.results.runs
        assert "NonLocFEM" in window.console.toPlainText()
    finally:
        window.close()


@pytest.mark.solver
@pytest.mark.skipif(not os.environ.get("NONLOCFEM_SOLVER"), reason="Set NONLOCFEM_SOLVER to run calculations")
def test_external_solver_study_then_2d_and_reopen(qt_app, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: errors.append(message))
    window = app.MainWindow()
    window.output.setText(str(tmp_path / "Результаты расчёта"))

    def calculate(count):
        window.run_button.click()
        assert not errors, errors
        deadline = monotonic() + 60
        while window.queue.active and monotonic() < deadline:
            QTest.qWait(20)
        assert not window.queue.active, window.console.toPlainText()
        assert window._successes == count and not window._failures, window.console.toPlainText()
        assert window.navigation.currentRow() == window.RESULTS
        assert len(window.results.runs) == count
        for job in window.results.runs:
            assert (job.folder / "solver.log").stat().st_size
            assert read_result(frames(job.folder, job.config)[-1].path).fields

    try:
        window.run_kind.setCurrentIndex(window.run_kind.findData("study"))
        window.study.axes["p1"].setText("0.25, 0.5, 1")
        window.study.axes["r1"].setText("0.2")
        calculate(3)
        assert len(window.results.chart.series) == 3
        study_folder = window.results.runs[0].folder.parent

        assert window._open_project(load_examples()[1].directory)
        calculate(1)
        assert window.results.views.currentWidget() is window.results.map_view
        assert window._open_project(window.results.runs[0].folder)
        assert window.mesh is not None
        assert window.console.toPlainText().strip()

        assert window._open_project(study_folder)
        assert len(window.results.chart.series) == 3
        assert len(window.results.runs) == 3
        assert not errors
    finally:
        if window.queue.active:
            window.queue.cancel()
            QTest.qWait(300)
        window.close()
