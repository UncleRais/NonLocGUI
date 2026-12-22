"""Geometry picking and transformations exercise the same paths as the preview."""

import math
import os
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from nonlocgui.widgets.canvas import MeshCanvas, _geometry_ticks, geometry_path
from nonlocgui.geometry.mesh import Shape


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def canvas(application):
    view = MeshCanvas()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.resize(780, 580)
    view.show()
    application.processEvents()
    yield view
    view.close()


def _drag(canvas, start, finish):
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas.viewport(), finish)
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=finish)


@pytest.mark.parametrize("operation,expected", [
    ("union", (True, True, True)),
    ("intersection", (False, True, False)),
    ("difference", (True, False, False)),
    ("symmetric_difference", (True, False, True)),
])
def test_boolean_preview_uses_operand_interiors(operation, expected):
    first = Shape("rectangle", 0, 0, 3, 2)
    second = Shape("rectangle", 2, 0, 3, 2)
    composite = Shape("boolean", 0, 0, 0, 0, operation, operands=(first, second))
    path = geometry_path(composite)
    assert tuple(path.contains(QPointF(x, 1)) for x in (1, 2.5, 4)) == expected


def test_boolean_transform_uses_backend_pivot_not_trimmed_result_center():
    composite = Shape("boolean", 4, -2, 0, 0, "difference", 90,
                      operands=(Shape("rectangle", 0, 0, 3, 2), Shape("rectangle", 2, 0, 3, 2)))
    assert composite.center == (6.5, -1)
    path = geometry_path(composite)
    assert path.contains(QPointF(6.5, -2.5))
    assert not path.contains(QPointF(6.5, 0.5))


@pytest.mark.parametrize("radius", (0.001, 1, 1000))
def test_curved_boolean_edges_stay_smooth_in_different_model_units(radius):
    half_disk = Shape("boolean", 0, 0, 0, 0, "difference", operands=(
        Shape("circle", 0, 0, radius, 0),
        Shape("rectangle", 0, -2 * radius, 2 * radius, 4 * radius),
    ))
    polygon = list(geometry_path(half_disk).toFillPolygon())
    area = abs(sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(polygon, polygon[1:]))) / 2
    assert area / radius ** 2 == pytest.approx(math.pi / 2, abs=0.002)


def test_annulus_hole_is_not_selected_but_underlying_geometry_is(canvas):
    ring = Shape("annulus", 0, 0, 2, 0, name="Ring", inner_radius=1)
    backing = Shape("rectangle", -0.3, -0.3, 0.6, 0.6, name="Core")
    records = {0: (backing, "Core"), 1: (ring, "Ring")}
    picked = []
    canvas.geometry_selected.connect(picked.append)
    canvas.show_geometry(records, 1)
    for point in (QPointF(0, 0), QPointF(1.5, 0), QPointF(0.7, 0)):
        QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canvas.mapFromScene(point))
    assert picked == [0, 1, -1]
    path = geometry_path(ring)
    assert not path.contains(QPointF(0, 0))
    assert path.contains(QPointF(-1.5, 0))


def test_locked_shape_can_be_selected_but_not_dragged_or_rotated(canvas):
    shape = Shape("rectangle", 0, 0, 3, 2, name="Fixed", locked=True)
    canvas.show_geometry({0: (shape, shape.name)}, 0)
    picked, changed = [], []
    canvas.geometry_selected.connect(picked.append)
    canvas.geometry_changed.connect(lambda *args: changed.append(args))
    center = canvas._geometry_center(shape)
    _drag(canvas, center, center + QPoint(30, -20))
    handle = canvas._rotation_handle(shape).toPoint()
    _drag(canvas, handle, center + QPoint(0, -100))
    assert picked[0] == 0
    assert not changed
    assert canvas._geometry_drag is None


def test_boolean_result_drag_and_rotation_preserve_immutable_operands(canvas):
    original = Shape("boolean", 0, 0, 0, 0, "union", name="Joined",
                     operands=(Shape("rectangle", 0, 0, 3, 2), Shape("circle", 3, 1, 1, 0)))
    records = {0: (original, original.name)}

    def move(row, x, y, angle):
        old, label = records[row]
        records[row] = replace(old, x=x, y=y, angle=angle), label
        canvas.show_geometry(records, row, fit=False)

    canvas.geometry_changed.connect(move)
    canvas.show_geometry(records, 0)
    center = canvas._geometry_center(original)
    finish = center + QPoint(35, -24)
    delta = canvas.mapToScene(finish) - canvas.mapToScene(center)
    _drag(canvas, center, finish)
    moved = records[0][0]
    assert moved.x == pytest.approx(delta.x())
    assert moved.y == pytest.approx(-delta.y())
    center = canvas._geometry_center(moved)
    handle = canvas._rotation_handle(moved).toPoint()
    _drag(canvas, handle, center + QPoint(0, -(handle - center).manhattanLength()))
    assert records[0][0].angle == pytest.approx(90, abs=1)
    assert records[0][0].operands == original.operands


def test_coordinate_ticks_follow_cartesian_values_and_zoom(canvas):
    shape = Shape("rectangle", -3, -2, 6, 4)
    canvas.show_geometry({0: (shape, "Sample")}, 0)
    visible, xs, ys = canvas._geometry_grid()
    assert 0 in xs and 0 in ys
    assert xs == tuple(sorted(xs)) and ys == tuple(sorted(ys))
    assert visible.contains(QPointF(-3, 2))
    assert canvas.mapFromScene(QPointF(0, -1)).y() < canvas.mapFromScene(QPointF(0, 0)).y()
    canvas.scale(2, 2)
    _visible, closer_xs, _ys = canvas._geometry_grid()
    assert closer_xs[1] - closer_xs[0] < xs[1] - xs[0]
    assert _geometry_ticks(10, 10, 300) == ()
    assert _geometry_ticks(float("nan"), 1, 300) == ()
