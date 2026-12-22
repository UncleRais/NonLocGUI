"""Qt smoke checks for draft geometry and boundary selection."""

import os
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMessageBox, QWidget

from nonlocgui.geometry import mesh_page
from nonlocgui.geometry import geometry_dialogs
from nonlocgui.geometry.mesh import Mesh2D, Shape
from nonlocgui.geometry.mesh_page import MeshPage
from nonlocgui.core.model import new_config


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(application):
    editor = MeshPage()
    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    host.resize(1200, 760)
    layout = QHBoxLayout(host)
    layout.addWidget(editor, 1)
    layout.addWidget(editor.canvas, 3)
    host.show()
    application.processEvents()
    yield editor
    host.close()


def _drag(canvas, start, finish):
    viewport = canvas.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(viewport, finish)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=finish)


def _draft(page, *figures):
    page.set_project(new_config(2, "thermal", "stationary"))
    page._figures = list(figures or (Shape("rectangle", 0, 0, 1, 1, name="Plate"),))
    page._refresh_shape_list(0)
    page.set_geometry_tools_active(True)
    page.preview_mode.setCurrentIndex(page.preview_mode.findData("geometry"))
    page._show_geometry()
    QApplication.processEvents()


def _modal(action, *inspectors):
    failures = []
    inspected = 0
    timer = QTimer()
    timer.setSingleShot(True)

    def answer():
        nonlocal inspected
        dialog = QApplication.activeModalWidget()
        try:
            assert dialog is not None
            inspect = inspectors[inspected]
            inspected += 1
            inspect(dialog)
            if inspected < len(inspectors):
                timer.start(0)
        except BaseException as error:
            failures.append(error)
            if dialog is not None:
                dialog.reject()

    timer.timeout.connect(answer)
    timer.start(0)
    try:
        action()
    finally:
        timer.stop()
    if failures:
        raise failures[0]
    assert inspected == len(inspectors)


def _type(editor, text):
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(editor, Qt.Key.Key_Backspace)
    QTest.keyClicks(editor, text)


def test_draft_drag_and_exact_angle_stay_in_sync(page):
    _draft(page)
    original = page._shape(0)
    point = page.canvas._geometry_center(original)
    target = point + QPoint(40, -25)
    displacement = page.canvas.mapToScene(target) - page.canvas.mapToScene(point)
    _drag(page.canvas, point, target)
    moved = page._shape(0)
    assert moved.x == pytest.approx(original.x + displacement.x())
    assert moved.y == pytest.approx(original.y - displacement.y())

    handle = page.canvas._rotation_handle(moved).toPoint()
    center = page.canvas._geometry_center(moved)
    _drag(page.canvas, handle, center + QPoint(0, -(handle - center).manhattanLength()))
    assert page._shape(0).angle == pytest.approx(90, abs=1)

    def set_angle(dialog):
        _type(dialog.editors["angle"], "37,5")
        dialog._accept()

    _modal(page._edit_shape, set_angle)
    assert page._shape(0).angle == 37.5

    page._figures[0] = replace(page._shape(0), x=500)
    page._refresh_shape_list(0)
    page._fit_view()
    center = page.canvas._geometry_center(page._shape(0))
    assert page.canvas.viewport().rect().contains(center)


def test_add_shape_commits_valid_parameters_after_kind_choice(page):
    _draft(page)
    original = list(page._figures)
    _modal(page._add_shape, lambda dialog: dialog.reject())
    assert page._figures == original

    def choose(dialog):
        dialog._choose("circle")

    def commit(dialog):
        _type(dialog.name, "Ring")
        _type(dialog.editors["width"], "1")
        _type(dialog.editors["inner_radius"], "2")
        dialog._accept()
        assert dialog.isVisible() and dialog.error.text()
        assert page._figures == original
        _type(dialog.editors["inner_radius"], "0,5")
        dialog._accept()

    _modal(page._add_shape, choose, commit)
    assert len(page._figures) == 2
    assert page._shape(1).kind == "circle"
    assert page._shape(1).name == "Ring"
    assert page._shape(1).inner_radius == 0.5
    assert page._selected_shape_row() == 1


def test_modal_size_edit_validates_before_committing_and_cancel_restores_draft(page):
    _draft(page)
    original = page._shape(0)

    def cancel(dialog):
        _type(dialog.editors["height"], "2.5")
        assert page._shape(0) == original
        dialog.reject()

    _modal(page._edit_shape, cancel)
    assert page._shape(0) == original

    def commit(dialog):
        _type(dialog.editors["height"], "-")
        QTest.keyClick(dialog.editors["height"], Qt.Key.Key_Tab)
        dialog._accept()
        assert dialog.isVisible() and dialog.error.text()
        assert page._shape(0) == original
        _type(dialog.editors["height"], "0,8")
        _type(dialog.editors["width"], "1.75")
        dialog._accept()

    _modal(page._edit_shape, commit)
    assert page._shape(0).height == 0.8
    assert page._shape(0).width == 1.75


def test_lock_preserves_geometry_and_blocks_canvas_transformations(page):
    _draft(page)
    original = page._shape(0)
    center = page.canvas._geometry_center(original)
    handle = page.canvas._rotation_handle(original).toPoint()
    page._generated_mesh = page.mesh = Mesh2D([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)])
    page._generated_spec = page._geometry_spec()

    page._toggle_shape_lock(0)
    locked = page._shape(0)
    assert locked.locked
    assert not page.geometry_pending
    _drag(page.canvas, center, center + QPoint(35, 20))
    assert page._selected_shape_row() == 0
    _drag(page.canvas, handle, center + QPoint(0, -80))
    assert page._shape(0) == locked
    QTest.mouseClick(page.canvas.viewport(), Qt.MouseButton.LeftButton, pos=center)

    def inspect(dialog):
        for field in ("x", "y", "width", "height", "angle"):
            assert not dialog.editors[field].isEnabled()
        assert dialog.name.isEnabled()
        dialog.reject()

    _modal(page._edit_shape, inspect)
    page._toggle_shape_lock(0)
    assert page._shape(0) == original
    assert not page.geometry_pending


def test_boolean_cancel_and_failed_result_leave_original_figures_intact(page, monkeypatch):
    first = Shape("rectangle", 0, 0, 2, 1, name="Plate")
    second = Shape("circle", 1, 0.5, 0.2, 0, name="Hole")
    _draft(page, first, second)
    original = tuple(page._figures)
    selected = page._selected_shape_row()

    def choose(dialog):
        dialog._choose("difference")

    _modal(page._apply_operation, choose, lambda dialog: dialog.reject())
    assert tuple(page._figures) == original
    assert page._selected_shape_row() == selected

    def fail(*_):
        raise ValueError("Empty Boolean result")

    monkeypatch.setattr(geometry_dialogs, "combine_shapes", fail)

    def failed_result(dialog):
        dialog.first.setCurrentIndex(0)
        dialog.second.setCurrentIndex(1)
        dialog._accept()
        assert dialog.isVisible()
        assert dialog.error.text() == "Empty Boolean result"
        assert tuple(page._figures) == original
        dialog.reject()

    _modal(page._apply_operation, choose, failed_result)
    assert tuple(page._figures) == original
    assert page._selected_shape_row() == selected


def test_boolean_commit_replaces_operands_only_after_acceptance(page, monkeypatch):
    first = Shape("rectangle", 0, 0, 2, 1, name="Plate")
    second = Shape("circle", 1, 0.5, 0.2, 0, name="Hole")
    _draft(page, first, second)
    page._generated_mesh = page.mesh = Mesh2D([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)])
    page._generated_spec = page._geometry_spec()
    result = Shape("boolean", 0, 0, 0, 0, operation="difference", name="Perforated",
                   operands=(first, second))
    called = []

    def combine(a, b, operation, name):
        called.append((a, b, operation, name))
        return result

    monkeypatch.setattr(geometry_dialogs, "combine_shapes", combine)

    def choose(dialog):
        dialog._choose("difference")

    def accept(dialog):
        dialog.first.setCurrentIndex(0)
        dialog.second.setCurrentIndex(1)
        _type(dialog.result_name, result.name)
        assert page._figures == [first, second] and not page.geometry_pending
        dialog._accept()

    _modal(page._apply_operation, choose, accept)
    assert called == [(first, second, "difference", result.name)]
    assert page._figures == [result]
    assert page.geometry_pending


def test_failed_mesh_generation_keeps_previous_mesh_and_stale_draft(page, monkeypatch):
    _draft(page)
    original_mesh = Mesh2D([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)])
    monkeypatch.setattr(mesh_page, "generate_mesh", lambda *_: original_mesh)
    changes = []
    page.changed.connect(lambda: changes.append(page.mesh))
    page._generate()
    assert page.mesh is original_mesh and not page.geometry_pending
    generated = page._generated_spec
    page._figures[0] = replace(page._shape(0), height=2)
    page._refresh_shape_list(0)
    assert page.geometry_pending

    def fail(*_):
        raise ValueError("No valid mesh")

    errors = []
    monkeypatch.setattr(mesh_page, "generate_mesh", fail)
    monkeypatch.setattr(QMessageBox, "warning", lambda _, __, message: errors.append(message))
    page._generate()
    assert errors == ["No valid mesh"]
    assert page.mesh is original_mesh and page._generated_spec == generated
    assert page.geometry_pending
    assert changes == [original_mesh]

    replacement = Mesh2D([(0, 0), (1, 0), (0, 2)], [(0, 1, 2)])
    monkeypatch.setattr(mesh_page, "generate_mesh", lambda *_: replacement)
    page._generate()
    assert page.mesh is replacement and not page.geometry_pending
    assert changes == [original_mesh, replacement]


def test_draft_view_leaves_computational_mesh_available_for_bc(page):
    _draft(page)
    mesh = Mesh2D([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)], boundaries={"lower": [(0, 1)]})
    page.set_project(new_config(2, "thermal", "stationary"), mesh)
    page.set_geometry_tools_active(True)
    page.preview_mode.setCurrentIndex(page.preview_mode.findData("geometry"))
    assert page.canvas._geometry is not None
    page.set_geometry_tools_active(False)
    page.highlight_boundary("lower")
    assert page.canvas._mesh is mesh and page.canvas._selected == {(0, 1)}
    assert page.preview_mode.currentData() == "geometry"


def test_1d_endpoints_open_distinct_boundary_conditions(page):
    page.set_project(new_config(1, "thermal", "stationary"))
    picked = []
    page.boundary_requested.connect(picked.append)
    for key, point in page.canvas._segment_endpoints():
        QTest.mouseClick(page.canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
        assert page._highlighted_endpoint == key
    assert picked == ["left", "right"]
