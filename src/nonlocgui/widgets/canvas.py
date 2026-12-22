"""Qt views for mesh marking and result plots."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPolygonF, QTextOption, QTransform,
)
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QRubberBand, QWidget

from nonlocgui.geometry.mesh import Shape
from nonlocgui.i18n import tr
from nonlocgui.postprocessing.results import axis_range, color_range, triangles
from nonlocgui.widgets.theme import SERIES_COLORS as PALETTE
from nonlocgui.widgets.theme import theme_color


def corners(cell):
    return cell[:3] if len(cell) in (3, 6) else cell[:4]


def exterior_edges(cells):
    edges = {}
    for cell in cells:
        outline = corners(cell)
        for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1])):
            key = tuple(sorted((a, b)))
            midside = () if len(cell) == len(outline) else (cell[len(outline) + i],)
            edges[key] = None if key in edges else (a, b, *midside)
    return {key: record for key, record in edges.items() if record is not None}


def _pen(color, width=1):
    pen = QPen(QColor(color), width)
    pen.setCosmetic(True)
    return pen


def geometry_path(shape):
    """Preview the immutable geometry tree in Cartesian model coordinates."""
    path = QPainterPath()
    if shape.kind == "boolean":
        first, second = (geometry_path(operand) for operand in shape.operands)
        # Qt flattens curved edges during CSG with an absolute path-unit tolerance.
        # Normalize first so millimetres and metres produce equally smooth arcs.
        bounds = first.boundingRect().united(second.boundingRect())
        extent = max(bounds.width(), bounds.height())
        scale = 4096 / extent if extent else 1
        normalization = QTransform().scale(scale, scale).translate(-bounds.center().x(), -bounds.center().y())
        first, second = normalization.map(first), normalization.map(second)
        if shape.operation == "union":
            path = first.united(second)
        elif shape.operation == "intersection":
            path = first.intersected(second)
        elif shape.operation == "difference":
            path = first.subtracted(second)
        elif shape.operation == "symmetric_difference":
            path = first.united(second).subtracted(first.intersected(second))
        else:
            raise ValueError(f"Unknown Boolean operation: {shape.operation}")
        inverse, _invertible = normalization.inverted()
        path = inverse.map(path)
        cx, cy = shape.center
        pivot = cx - shape.x, cy - shape.y
        transform = QTransform().translate(shape.x, shape.y)
        transform.translate(*pivot).rotate(shape.angle).translate(-pivot[0], -pivot[1])
    else:
        cx, cy = shape.center
        if shape.kind == "rectangle":
            path.addRect(shape.x, shape.y, shape.width, shape.height)
        elif shape.kind in ("circle", "annulus"):
            radius = shape.width
            path.addEllipse(QPointF(cx, cy), radius, radius)
            if shape.inner_radius:
                path.addEllipse(QPointF(cx, cy), shape.inner_radius, shape.inner_radius)
                path.setFillRule(Qt.FillRule.OddEvenFill)
        else:
            raise ValueError(f"Unknown geometry kind: {shape.kind}")
        transform = QTransform().translate(cx, cy).rotate(shape.angle).translate(-cx, -cy)
    return transform.map(path)


def _geometry_ticks(low, high, pixels):
    """Readable decimal grid spacing, stable while panning at a fixed zoom."""
    span = high - low
    if not math.isfinite(span) or span <= 0 or pixels <= 0:
        return ()
    raw = span * 85 / pixels
    decade = 10 ** math.floor(math.log10(raw))
    step = next(factor * decade for factor in (1, 2, 5, 10) if factor * decade >= raw)
    start = math.ceil(low / step)
    finish = min(math.floor(high / step), start + 200)
    return tuple(0.0 if abs(index * step) < step * 1e-9 else index * step
                 for index in range(start, finish + 1))


COLOR_MAPS = (
    ("spectrum", "Спектр", "Spectrum"),
    ("viridis", "Виридис", "Viridis"),
    ("plasma", "Плазма", "Plasma"),
    ("inferno", "Инферно", "Inferno"),
    ("coolwarm", "Холодная — тёплая", "Cool to warm"),
    ("gray", "Оттенки серого", "Grayscale"),
)
_COLOR_ANCHORS = {
    "viridis": ("#440154", "#482878", "#3e4989", "#31688e", "#26828e", "#1f9e89",
                "#35b779", "#6ece58", "#b5de2b", "#fde725"),
    "plasma": ("#0d0887", "#46039f", "#7201a8", "#9c179e", "#bd3786", "#d8576b",
               "#ed7953", "#fb9f3a", "#fdca26", "#f0f921"),
    "inferno": ("#000004", "#1b0c41", "#4a0c6b", "#781c6d", "#a52c60", "#cf4446",
                "#ed6925", "#fb9b06", "#f7d13d", "#fcffa4"),
    "coolwarm": ("#3b4cc0", "#8db0fe", "#dddcdc", "#f49a7b", "#b40426"),
    "gray": ("#101010", "#f4f4f4"),
}


@dataclass(frozen=True)
class MapStyle:
    palette: str = "spectrum"
    limits: tuple[float | None, float | None] = (None, None)
    auto_range: str = "frame"
    reverse: bool = False
    ticks: int = 5
    show_mesh: bool = False
    scale_title: str = ""


@dataclass(frozen=True)
class ColorScale:
    low: float
    high: float
    stops: tuple[tuple[float, QColor], ...]

    def color(self, value):
        if not math.isfinite(value):
            return QColor("#b7bdc5")
        fraction = (value - self.low) / (self.high - self.low) if self.high != self.low else 0.5
        if fraction <= 0:
            return self.stops[0][1]
        if fraction >= 1:
            return self.stops[-1][1]
        for (left, first), (right, last) in zip(self.stops, self.stops[1:]):
            if fraction <= right:
                weight = (fraction - left) / (right - left)
                return QColor.fromRgbF(
                    first.redF() + (last.redF() - first.redF()) * weight,
                    first.greenF() + (last.greenF() - first.greenF()) * weight,
                    first.blueF() + (last.blueF() - first.blueF()) * weight,
                )
        return self.stops[-1][1]

    def gradient_stops(self, minimum, maximum):
        width = maximum - minimum
        stops = [(0.0, self.color(minimum))]
        for position, color in self.stops:
            value = self.low + position * (self.high - self.low)
            if minimum < value < maximum:
                stops.append(((value - minimum) / width, color))
        stops.append((1.0, self.color(maximum)))
        return stops


def make_color_scale(automatic, style):
    low, high = color_range(automatic, style.limits)
    if style.palette == "spectrum":
        stops = tuple((1 - hue / 0.66, QColor.fromHsvF(hue, 0.82, 0.87))
                      for hue in (0.66, 0.5, 1 / 3, 1 / 6, 0.0))
    else:
        anchors = _COLOR_ANCHORS[style.palette]
        stops = tuple((index / (len(anchors) - 1), QColor(color)) for index, color in enumerate(anchors))
    if style.reverse:
        stops = tuple((1 - position, color) for position, color in reversed(stops))
    return ColorScale(low, high, stops)


def _triangle_brush(points, values, scale):
    start, middle, end = sorted(zip(points, values), key=lambda point: point[1])
    if not all(math.isfinite(value) for value in values) or end[1] == start[1] or scale.high == scale.low:
        return QBrush(scale.color(sum(values) / len(values)))
    dx, dy = middle[0] - start[0], end[0] - start[0]
    det = dx.x() * dy.y() - dx.y() * dy.x()
    if det == 0:
        return QBrush(scale.color(middle[1]))
    dv, dv_max = middle[1] - start[1], end[1] - start[1]
    gx = (dv * dy.y() - dv_max * dx.y()) / det
    gy = (dv_max * dx.x() - dv * dy.x()) / det
    norm = gx * gx + gy * gy
    gradient = QLinearGradient(start[0], start[0] + QPointF(gx, gy) * (dv_max / norm))
    gradient.setStops(scale.gradient_stops(start[1], end[1]))
    return QBrush(gradient)


class ColorBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(157)
        self.scale = None
        self.title = ""
        self.ticks = 5

    def set_scale(self, scale, title, ticks):
        self.scale, self.title, self.ticks = scale, title, ticks
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme_color("plot")))
        if self.scale is None:
            return
        scale = self.scale
        painter.setPen(QColor(theme_color("plot_text")))
        title_font = QFont(self.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        title_height = 2 * QFontMetricsF(title_font).height() + 4
        option = QTextOption(Qt.AlignmentFlag.AlignLeft)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        painter.drawText(QRectF(12, 12, self.width() - 24, title_height), self.title, option)
        top = title_height + 24
        bottom = self.height() - 24
        if bottom <= top:
            return
        rect = QRectF(16, top, 22, bottom - top)
        if scale.low == scale.high:
            painter.fillRect(rect, scale.color(scale.low))
            ticks = (0.5,)
        else:
            gradient = QLinearGradient(rect.bottomLeft(), rect.topLeft())
            gradient.setStops(list(scale.stops))
            painter.fillRect(rect, QBrush(gradient))
            ticks = tuple(index / (self.ticks - 1) for index in range(self.ticks))
        painter.setPen(QColor(theme_color("plot_muted")))
        painter.drawRect(rect)
        painter.setFont(self.font())
        metrics = QFontMetricsF(self.font())
        for fraction in ticks:
            y = rect.bottom() - fraction * rect.height()
            painter.drawLine(QPointF(rect.right(), y), QPointF(rect.right() + 7, y))
            value = scale.low + fraction * (scale.high - scale.low)
            painter.drawText(QPointF(rect.right() + 12, y + (metrics.ascent() - metrics.descent()) / 2), f"{value:.6g}")


@dataclass
class _GeometryDrag:
    index: int
    shape: Shape
    origin: QPointF
    angle: float
    heading: float | None = None


class MeshCanvas(QGraphicsView):
    picked = Signal(str, object)
    geometry_selected = Signal(int)
    geometry_changed = Signal(int, float, float, float)
    segment_boundary_picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QColor(theme_color("plot")))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(240)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._press = None
        self._pan = None
        self._auto_fit = True
        self._rubber = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self.mode = "cell"
        self._mesh = None
        self._segments = None
        self._geometry = None
        self._geometry_items = {}
        self._geometry_drag = None
        self._items = {}
        self._edge_items = {}
        self._selected = set()
        self._cell_regions = {}
        self._edge_regions = {}

    def _polygon(self, points, cell):
        return QPolygonF([QPointF(points[node][0], -points[node][1]) for node in corners(cell)])

    def _set_extent(self, bounds, *, fit=True):
        extent = max(bounds.width(), bounds.height(), 1e-12)
        pad = extent * 0.08
        self.scene().setSceneRect(bounds.adjusted(-pad, -pad, pad, pad))
        if fit:
            self.fit_mesh()

    def _set_point_extent(self, points, *, fit=True):
        xs, ys = zip(*points)
        self._set_extent(QRectF(QPointF(min(xs), -max(ys)), QPointF(max(xs), -min(ys))), fit=fit)

    def fit_mesh(self):
        self._auto_fit = True
        self.resetTransform()
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_auto_fit", False):
            self.fit_mesh()

    def refresh_theme(self):
        self.setBackgroundBrush(QColor(theme_color("plot")))
        if self._geometry is not None:
            records, selected = self._geometry
            self.show_geometry(records, selected, fit=False)
        elif self._mesh is not None:
            self.show_mesh(self._mesh, self._selected, self.mode, fit=False)
        elif self._segments is not None:
            auto_fit = self._auto_fit
            transform = self.transform()
            center = self.mapToScene(self.viewport().rect().center())
            materials, order, segment, endpoint = self._segments
            self.show_segments(materials, order, segment=segment, endpoint=endpoint)
            if not auto_fit:
                self.setTransform(transform)
                self.centerOn(center)
                self._auto_fit = False
        self.viewport().update()

    def show_mesh(self, mesh, selection=(), mode="cell", *, fit=True):
        saved_transform = self.transform()
        saved_center = self.mapToScene(self.viewport().rect().center())
        self.scene().clear()
        self._mesh = mesh
        self._segments = None
        self._geometry = None
        self._geometry_drag = None
        self._items = {}
        self._edge_items = {}
        self.mode = mode
        self._selected = set(selection)
        self._cell_regions = {}
        self._edge_regions = {}
        if mesh is None:
            return
        mesh_line = theme_color("mesh_line")
        mesh_boundary = theme_color("mesh_boundary")
        mesh_selected = theme_color("mesh_selected")
        unmarked = theme_color("mesh_unmarked")
        groups = {}
        for i, (name, cells) in enumerate(mesh.regions.items()):
            groups[name] = PALETTE[i % len(PALETTE)]
            self._cell_regions.update((cell, name) for cell in cells)
        for cell_index, cell in enumerate(mesh.cells):
            name = self._cell_regions.get(cell_index)
            color = QColor(groups.get(name, unmarked))
            color.setAlpha(205 if cell_index in self._selected and mode == "cell" else 118)
            item = self.scene().addPolygon(self._polygon(mesh.points, cell), _pen(mesh_line, 0), QBrush(color))
            item.setData(0, "cell")
            item.setData(1, cell_index)
            self._items[cell_index] = item
        outlines = exterior_edges(mesh.cells)
        edges = dict.fromkeys(outlines)
        for name, records in mesh.boundaries.items():
            for edge in records:
                key = tuple(sorted(edge[:2]))
                edges[key] = name
                outlines[key] = edge
        for edge, group in edges.items():
            path = self._edge_path(mesh.points, outlines[edge])
            color = mesh_selected if edge in self._selected and mode == "edge" else mesh_boundary if group else mesh_line
            line = self.scene().addPath(path, _pen(color, 0))
            line.setZValue(1)
            line.setData(0, "edge")
            line.setData(1, edge)
            self._edge_items[edge] = line
            self._edge_regions[edge] = group
        if fit:
            self._set_point_extent(mesh.points)
        else:
            self.setTransform(saved_transform)
            self.centerOn(saved_center)

    def select(self, selection):
        selected = set(selection)
        for key in self._selected ^ selected:
            if self.mode == "cell" and key in self._items:
                item = self._items[key]
                brush = item.brush()
                color = brush.color()
                color.setAlpha(205 if key in selected else 118)
                brush.setColor(color)
                item.setBrush(brush)
            elif self.mode == "edge" and key in self._edge_items:
                group = self._edge_regions[key]
                role = "mesh_selected" if key in selected else "mesh_boundary" if group else "mesh_line"
                self._edge_items[key].setPen(_pen(theme_color(role), 0))
        self._selected = selected
        self.viewport().update()

    def show_segments(self, materials, order=1, *, segment=None, endpoint=None):
        self.scene().clear()
        self._mesh = None
        self._geometry = None
        self._geometry_drag = None
        self._segments = (materials, order, segment, endpoint)
        if not materials:
            return
        length = sum(segment["length"] for segment in materials)
        x = 0.0
        tick = length * 0.018
        for i, material in enumerate(materials):
            span = material["length"]
            count = material["elements_count"] * order
            color = PALETTE[i % len(PALETTE)]
            self.scene().addLine(x, 0, x + span, 0, _pen(color, 8 if i == segment else 4))
            stride = max(1, math.ceil(count / 300))
            for j in range(0, count + 1, stride):
                at = x + span * j / count
                self.scene().addLine(at, -tick, at, tick, _pen(color))
            x += span
        self._set_extent(QRectF(0, -tick * 3, length, tick * 6))

    def show_field(self, result, field, *, style=MapStyle(), automatic=None, fit=True):
        saved_center = self.mapToScene(self.viewport().rect().center()) if not fit else None
        self.scene().clear()
        self._mesh = None
        self._segments = None
        self._geometry = None
        self._geometry_drag = None
        values = result.fields[field]
        if automatic is None:
            finite = [value for value in values if math.isfinite(value)]
            if not finite:
                raise ValueError(tr("Поле не содержит конечных значений.", "The field has no finite values."))
            automatic = min(finite), max(finite)
        scale = make_color_scale(automatic, style)
        for cell in result.cells:
            for triangle in triangles(cell):
                points = [QPointF(result.points[node][0], -result.points[node][1]) for node in triangle]
                brush = _triangle_brush(points, [values[node] for node in triangle], scale)
                self.scene().addPolygon(QPolygonF(points), QPen(Qt.PenStyle.NoPen), brush)
            if style.show_mesh:
                outline = corners(cell)
                if len(cell) > len(outline):
                    outline = tuple(node for pair in zip(outline, cell[len(outline):]) for node in pair)
                points = [QPointF(result.points[node][0], -result.points[node][1]) for node in outline]
                self.scene().addPolygon(QPolygonF(points), _pen(theme_color("mesh_line"), 0)).setZValue(1)
        self._set_point_extent(result.points, fit=fit)
        if saved_center is not None:
            self.centerOn(saved_center)
        return scale

    @staticmethod
    def _edge_path(points, edge):
        a, b, *mid = (QPointF(points[node][0], -points[node][1]) for node in edge)
        path = QPainterPath(a)
        if mid:
            path.quadTo(2 * mid[0] - (a + b) * 0.5, b)
        else:
            path.lineTo(b)
        return path

    def show_geometry(self, records, selected, *, fit=True):
        saved_center = self.mapToScene(self.viewport().rect().center()) if not fit else None
        self.scene().clear()
        self._mesh = None
        self._segments = None
        self._geometry = (records, selected)
        self._geometry_items.clear()
        bounds = QRectF()
        for index, (shape, _label) in records.items():
            x, y = shape.center
            color = QColor(PALETTE[index % len(PALETTE)])
            fill = QColor(color)
            fill.setAlpha(137 if index == selected else 68)
            pen = QPen(Qt.PenStyle.NoPen)
            if shape.kind == "circle" and not shape.inner_radius:
                radius = shape.width
                item = self.scene().addEllipse(-radius, -radius, 2 * radius, 2 * radius, pen, QBrush(fill))
                item.setPos(x, -y)
                item.setRotation(-shape.angle)
            elif shape.kind == "rectangle":
                item = self.scene().addRect(-shape.width / 2, -shape.height / 2, shape.width, shape.height, pen, QBrush(fill))
                item.setPos(x, -y)
                item.setRotation(-shape.angle)
            else:
                path = QTransform.fromScale(1, -1).map(geometry_path(shape))
                item = self.scene().addPath(path, pen, QBrush(fill))
            self._geometry_items[index] = item
            bounds = bounds.united(item.sceneBoundingRect())
        if not bounds.isEmpty() and (fit or self._geometry_drag is None):
            # Leave room for coordinate rulers and the screen-sized rotation handle.
            available = max(80, min(self.viewport().width(), self.viewport().height()) - 100)
            margin = max(bounds.width(), bounds.height()) * max(0.12, 50 / available)
            bounds = bounds.adjusted(-margin, -margin, margin, margin)
            self.scene().setSceneRect(bounds if fit else self.sceneRect().united(bounds))
            if fit:
                self.fit_mesh()
        elif not records:
            self.scene().setSceneRect(-1, -1, 2, 2)
            if fit:
                self.fit_mesh()
        if saved_center is not None:
            self.centerOn(saved_center)
        self.viewport().update()

    def _geometry_center(self, shape):
        x, y = shape.center
        return self.mapFromScene(QPointF(x, -y))

    def _rotation_handle(self, shape):
        angle = math.radians(shape.angle)
        x, y = shape.center
        if shape.kind == "rectangle":
            radius = shape.width / 2
        elif shape.kind in ("circle", "annulus"):
            radius = shape.width
        else:
            inverse = QTransform().translate(x, y).rotate(-shape.angle).translate(-x, -y)
            bounds = inverse.map(geometry_path(shape)).boundingRect()
            radius = max(abs(bounds.left() - x), abs(bounds.right() - x), bounds.width() / 2)
        edge = self.mapFromScene(QPointF(x + radius * math.cos(angle), -y - radius * math.sin(angle)))
        return QPointF(edge) + QPointF(21 * math.cos(angle), -21 * math.sin(angle))

    def _heading(self, position, shape):
        center = self._geometry_center(shape)
        return math.degrees(math.atan2(center.y() - position.y(), position.x() - center.x()))

    def _start_geometry_drag(self, position):
        records, selected = self._geometry
        if selected in records:
            shape, _ = records[selected]
            if not shape.locked and (self._rotation_handle(shape) - position).manhattanLength() <= 18:
                self._geometry_drag = _GeometryDrag(selected, shape, QPointF(), shape.angle, self._heading(position, shape))
                return
        point = self.mapToScene(position.toPoint())
        index = next((index for index, item in reversed(self._geometry_items.items())
                      if item.contains(item.mapFromScene(point))), -1)
        self.geometry_selected.emit(index)
        if index >= 0:
            shape, _ = records[index]
            if not shape.locked:
                self._geometry_drag = _GeometryDrag(index, shape, point, shape.angle)

    def _move_geometry(self, event):
        drag = self._geometry_drag
        shape = drag.shape
        if shape.locked:
            return
        if drag.heading is None:
            offset = self.mapToScene(event.position().toPoint()) - drag.origin
            self.geometry_changed.emit(drag.index, shape.x + offset.x(), shape.y - offset.y(), shape.angle)
        else:
            heading = self._heading(event.position(), shape)
            drag.angle += (heading - drag.heading + 180) % 360 - 180
            drag.heading = heading
            snapped = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            angle = round(drag.angle / 15) * 15 if snapped else drag.angle
            self.geometry_changed.emit(drag.index, shape.x, shape.y, angle)

    def _segment_endpoints(self):
        if self._segments is None or not self._segments[0]:
            return ()
        length = sum(segment["length"] for segment in self._segments[0])
        return tuple((key, self.mapFromScene(QPointF(x, 0))) for key, x in (("left", 0), ("right", length)))

    def _geometry_grid(self):
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        xs = _geometry_ticks(visible.left(), visible.right(), self.viewport().width())
        ys = _geometry_ticks(-visible.bottom(), -visible.top(), self.viewport().height())
        return visible, xs, ys

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        if self._geometry is None:
            return
        visible, xs, ys = self._geometry_grid()
        for color, values, vertical in (("plot_grid", xs, True), ("plot_grid", ys, False)):
            for value in values:
                painter.setPen(_pen(theme_color("plot_muted" if value == 0 else color), 1))
                if vertical:
                    painter.drawLine(QPointF(value, visible.top()), QPointF(value, visible.bottom()))
                else:
                    painter.drawLine(QPointF(visible.left(), -value), QPointF(visible.right(), -value))

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if self._mesh is not None and self.mode == "edge" and self._selected:
            selected = [self._edge_items[edge].path() for edge in self._selected if edge in self._edge_items]
            for color, width in ((theme_color("plot"), 10), (theme_color("mesh_selected"), 6)):
                pen = _pen(color, width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for path in selected:
                    painter.drawPath(path)
        if self._geometry is None and self._segments is None:
            return
        if self._geometry is not None:
            records, selected = self._geometry
            # Draw outlines after every fill so overlapping bodies remain identifiable.
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for index in sorted(records, key=lambda row: row == selected):
                pen = _pen(theme_color("mesh_selected") if index == selected else PALETTE[index % len(PALETTE)],
                           2.5 if index == selected else 1.4)
                if records[index][0].locked:
                    pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                item = self._geometry_items[index]
                painter.drawPath(item.mapToScene(item.shape()))
        painter.save()
        painter.resetTransform()
        if self._geometry is not None:
            self._draw_geometry_axes(painter)
            self._draw_geometry_tools(painter)
        elif self._segments[0]:
            self._draw_segment_endpoints(painter)
        painter.restore()

    def _draw_geometry_axes(self, painter):
        _visible, xs, ys = self._geometry_grid()
        metrics = painter.fontMetrics()
        left = max(48, max((metrics.horizontalAdvance(f"{value:.5g}") for value in ys), default=0) + 12)
        bottom = self.viewport().height() - metrics.height() - 15
        right = self.viewport().width() - 13
        top = 17
        background = QColor(theme_color("plot"))
        painter.fillRect(QRectF(0, 0, left - 1, self.viewport().height()), background)
        painter.fillRect(QRectF(left, bottom + 1, self.viewport().width() - left,
                                self.viewport().height() - bottom), background)
        painter.setPen(_pen(theme_color("plot_muted"), 1.2))
        painter.drawLine(QPointF(left, top), QPointF(left, bottom))
        painter.drawLine(QPointF(left, bottom), QPointF(right, bottom))
        painter.drawLine(QPointF(left, top), QPointF(left - 4, top + 7))
        painter.drawLine(QPointF(left, top), QPointF(left + 4, top + 7))
        painter.drawLine(QPointF(right, bottom), QPointF(right - 7, bottom - 4))
        painter.drawLine(QPointF(right, bottom), QPointF(right - 7, bottom + 4))
        painter.setPen(QColor(theme_color("plot_text")))
        painter.drawText(QPointF(right - 5, bottom - 10), "x")
        painter.drawText(QPointF(left + 10, top + 5), "y")
        for value in xs:
            x = self.mapFromScene(QPointF(value, 0)).x()
            if left + 20 < x < right - 15:
                painter.drawLine(QPointF(x, bottom - 3), QPointF(x, bottom + 3))
                painter.drawText(QRectF(x - 42, bottom + 5, 84, metrics.height()),
                                 Qt.AlignmentFlag.AlignHCenter, f"{value:.5g}")
        for value in ys:
            y = self.mapFromScene(QPointF(0, -value)).y()
            if top + 17 < y < bottom - 12:
                painter.drawLine(QPointF(left - 3, y), QPointF(left + 3, y))
                painter.drawText(QRectF(2, y - metrics.height() / 2, left - 10, metrics.height()),
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{value:.5g}")

    def _draw_geometry_tools(self, painter):
        records, selected = self._geometry
        placed = []
        for index, (shape, label) in records.items():
            label = label or shape.name
            if shape.locked:
                label += tr(" · закреплено", " · locked")
            point = self._geometry_center(shape)
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(label) + 14
            rect = QRectF(point.x() - width / 2, point.y() + 7, width, metrics.height() + 6)
            while any(rect.intersects(previous) for previous in placed):
                rect.translate(0, rect.height() + 3)
            placed.append(rect)
            painter.setPen(_pen(PALETTE[index % len(PALETTE)], 2 if index == selected else 1))
            painter.setBrush(QColor(theme_color("plot")))
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(QColor(theme_color("plot_text")))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        if selected not in records:
            return
        shape, _ = records[selected]
        if shape.locked:
            return
        center = QPointF(self._geometry_center(shape))
        handle = self._rotation_handle(shape)
        color = QColor(theme_color("mesh_selected"))
        painter.setPen(_pen(color.name(), 2))
        painter.drawLine(center, handle)
        painter.setBrush(color)
        painter.drawEllipse(handle, 7, 7)
        painter.setPen(QColor(theme_color("plot_text")))
        label = f"{shape.angle:.1f}°"
        width = painter.fontMetrics().horizontalAdvance(label)
        label_x = 10 if handle.x() + width + 14 < self.viewport().width() else -width - 10
        label_y = -10 if handle.y() > 24 else 22
        painter.drawText(handle + QPointF(label_x, label_y), label)

    def _draw_segment_endpoints(self, painter):
        selected = self._segments[3]
        for key, point in self._segment_endpoints():
            active = selected == key
            color = theme_color("mesh_selected" if active else "mesh_boundary")
            painter.setPen(_pen(theme_color("plot"), 4))
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(point), 9 if active else 5, 9 if active else 5)
            label = tr("Левый", "Left") if key == "left" else tr("Правый", "Right")
            painter.setPen(QColor(color))
            painter.drawText(QRectF(point.x() - 30, point.y() + 15, 60, 25), Qt.AlignmentFlag.AlignHCenter, label)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan = event.position().toPoint()
            self._auto_fit = False
            event.accept()
        elif self._geometry is not None and event.button() == Qt.MouseButton.LeftButton:
            self._start_geometry_drag(event.position())
            event.accept()
        elif self._segments is not None and event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            for key, point in self._segment_endpoints():
                if (position - point).manhattanLength() <= 16:
                    self.segment_boundary_picked.emit(key)
                    event.accept()
                    return
            super().mousePressEvent(event)
        elif self._mesh is not None and event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            position = event.position().toPoint()
            delta = position - self._pan
            self._pan = position
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
        elif self._geometry_drag is not None:
            self._move_geometry(event)
            event.accept()
        elif self._press is not None:
            position = event.position().toPoint()
            if (position - self._press).manhattanLength() > 5:
                self._rubber.setGeometry(QRect(self._press, position).normalized())
                self._rubber.show()
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan is not None and event.button() == Qt.MouseButton.MiddleButton:
            self._pan = None
            event.accept()
            return
        if self._geometry_drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self._geometry_drag = None
            records, selected = self._geometry
            self.show_geometry(records, selected, fit=False)
            event.accept()
            return
        if self._press is None:
            return super().mouseReleaseEvent(event)
        position = event.position().toPoint()
        box = QRect(self._press, position).normalized()
        self._press = None
        self._rubber.hide()
        single = box.width() + box.height() <= 5
        if single:
            box.adjust(-5, -5, 5, 5)
        found = []
        for item in self.items(box):
            if item.data(0) == self.mode:
                key = item.data(1)
                found.append(tuple(key) if self.mode == "edge" else key)
        extend = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        region = ""
        if found and single and not extend:
            mapping = self._cell_regions if self.mode == "cell" else self._edge_regions
            region = mapping.get(found[0]) or ""
            found = [key for key, name in mapping.items() if name == region] if region else found[:1]
        if extend:
            found = sorted(self._selected.union(found))
        self.picked.emit(region, found)

    def wheelEvent(self, event):
        self._auto_fit = False
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.scale(factor, factor)


@dataclass(frozen=True)
class ChartStyle:
    title: str = ""
    x_label: str = ""
    y_label: str = ""
    label_size: int = 12
    line_width: float = 2.0
    show_grid: bool = True
    show_legend: bool = True
    x_limits: tuple[float | None, float | None] = (None, None)
    y_limits: tuple[float | None, float | None] = (None, None)
    line_style: str = "solid"


LINE_STYLES = (
    ("solid", "Сплошная", "Solid", Qt.PenStyle.SolidLine),
    ("dash", "Штриховая", "Dashed", Qt.PenStyle.DashLine),
    ("dot", "Точечная", "Dotted", Qt.PenStyle.DotLine),
    ("dash_dot", "Штрихпунктирная", "Dash-dot", Qt.PenStyle.DashDotLine),
    ("dash_dot_dot", "Штрих с двумя точками", "Dash-dot-dot", Qt.PenStyle.DashDotDotLine),
)
_PEN_STYLES = {key: style for key, _, _, style in LINE_STYLES}


@dataclass(frozen=True)
class ChartSeries:
    key: Path
    label: str
    x: Sequence[float]
    y: Sequence[float]
    palette_index: int


@dataclass(frozen=True)
class SeriesStyle:
    label: str = ""
    color: str = ""
    line_style: str = ""


class Chart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(260)
        self.series = []
        self.x_label = "x"
        self.y_label = ""
        self.bounds = None
        self.appearance = ChartStyle()
        self.series_styles: dict[Path, SeriesStyle] = {}
        families = set(QFontDatabase.families())
        fallback = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
        self._axis_family = next((name for name in ("Georgia", "Noto Serif", "DejaVu Serif") if name in families), fallback)

    def set_series(self, series, x_label, y_label, *, bounds=None):
        self.series, self.x_label, self.y_label = series, x_label, y_label
        self.bounds = bounds
        self.update()

    def set_appearance(self, appearance, series_styles=None):
        self.appearance = appearance
        if series_styles is not None:
            self.series_styles = series_styles
        self.update()

    def save_png(self, path):
        image = QImage(self.size() * 2, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(2)
        painter = QPainter(image)
        self._paint(painter)
        painter.end()
        return image.save(str(path))

    def paintEvent(self, _event):
        painter = QPainter(self)
        self._paint(painter)

    def _paint(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme_color("plot")))
        points = [(x, y) for curve in self.series for x, y in zip(curve.x, curve.y) if math.isfinite(x) and math.isfinite(y)]
        if not points:
            painter.setPen(QColor(theme_color("plot_muted")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("Нет данных для графика", "No plot data"))
            return
        if self.bounds is None:
            xs, ys = zip(*points)
            automatic_x, automatic_y = (min(xs), max(xs)), (min(ys), max(ys))
        else:
            automatic_x, automatic_y = self.bounds
        xmin, xmax = axis_range(automatic_x, self.appearance.x_limits)
        ymin, ymax = axis_range(automatic_y, self.appearance.y_limits, padding=0.04)
        axis_font = QFont(self._axis_family, self.appearance.label_size)
        axis_font.setWeight(QFont.Weight.DemiBold)
        title_font = QFont(axis_font)
        title_font.setPointSize(self.appearance.label_size + 2)
        tick_font = QFont(self.font())
        tick_font.setPointSize(max(8, self.appearance.label_size - 3))
        axis_metrics = QFontMetricsF(axis_font)
        title_metrics = QFontMetricsF(title_font)
        tick_metrics = QFontMetricsF(tick_font)
        fractions = tuple(index / 5 for index in range(6))
        x_ticks = [f"{xmin + fraction * (xmax - xmin):.4g}" for fraction in fractions]
        y_ticks = [f"{ymin + fraction * (ymax - ymin):.4g}" for fraction in fractions]
        tick_width = max(tick_metrics.horizontalAdvance(label) for label in y_ticks)
        edge = 22
        left = edge + max(tick_width + 10, tick_metrics.horizontalAdvance(x_ticks[0]) / 2)
        right = edge + tick_metrics.horizontalAdvance(x_ticks[-1]) / 2
        title_space = title_metrics.height() + 9 if self.appearance.title else 0
        axis_y = edge + title_space
        top = axis_y + axis_metrics.height() + 13
        legend_entries, legend_columns = self._legend_entries(self.width() - 2 * edge)
        legend_rows = math.ceil(len(legend_entries) / legend_columns)
        legend_height = legend_rows * (tick_metrics.height() + 4)
        bottom = edge + tick_metrics.height() + axis_metrics.height() + 24 + legend_height
        area = QRectF(left, top, max(1, self.width() - left - right), max(1, self.height() - top - bottom))
        self._caption(painter, self.appearance.title, title_font, edge, edge, self.width() - 2 * edge,
                      Qt.AlignmentFlag.AlignHCenter)
        self._caption(painter, self.appearance.y_label or self.y_label, axis_font, edge, axis_y,
                      self.width() - 2 * edge, Qt.AlignmentFlag.AlignLeft)
        self._caption(painter, self.appearance.x_label or self.x_label, axis_font, area.left(),
                      area.bottom() + tick_metrics.height() + 17, area.width(), Qt.AlignmentFlag.AlignHCenter)
        painter.setFont(tick_font)
        for fraction, x_label, y_label in zip(fractions, x_ticks, y_ticks):
            x = area.left() + fraction * area.width()
            y = area.bottom() - fraction * area.height()
            if self.appearance.show_grid:
                painter.setPen(QColor(theme_color("plot_grid")))
                painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            painter.setPen(QColor(theme_color("plot_muted")))
            painter.drawText(QPointF(x - tick_metrics.horizontalAdvance(x_label) / 2,
                                     area.bottom() + 7 + tick_metrics.ascent()), x_label)
            painter.drawText(QPointF(area.left() - 9 - tick_metrics.horizontalAdvance(y_label),
                                     y + (tick_metrics.ascent() - tick_metrics.descent()) / 2), y_label)
        painter.setPen(QColor(theme_color("plot_muted")))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        painter.drawLine(area.bottomLeft(), area.topLeft())
        painter.save()
        painter.setClipRect(area.adjusted(-1, -1, 1, 1))
        for curve in self.series:
            painter.setPen(self._curve_pen(curve))
            path, connected = QPainterPath(), False
            for x, y in zip(curve.x, curve.y):
                if not (math.isfinite(x) and math.isfinite(y)):
                    connected = False
                    continue
                point = QPointF(area.left() + area.width() * (x - xmin) / (xmax - xmin),
                                area.bottom() - area.height() * (y - ymin) / (ymax - ymin))
                if connected:
                    path.lineTo(point)
                else:
                    path.moveTo(point)
                connected = True
            painter.drawPath(path)
        painter.restore()
        self._draw_legend(painter, tick_metrics, legend_entries, legend_columns, edge, self.height() - edge - legend_height)

    @staticmethod
    def _caption(painter, label, font, x, y, width, alignment):
        if label:
            metrics = QFontMetricsF(font)
            painter.setPen(QColor(theme_color("plot_text")))
            painter.setFont(font)
            label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, max(0, width))
            painter.drawText(QRectF(x, y, width, metrics.height()), alignment, label)

    def _legend_entries(self, width):
        columns = max(1, min(3, int(width / 170)))
        if not self.appearance.show_legend or not self.series:
            return [], columns
        if len(self.series) == 1 and not self.series_styles.get(self.series[0].key, SeriesStyle()).label:
            return [], columns
        limit = 2 * columns
        visible = len(self.series) if len(self.series) <= limit else limit - 1
        entries = [(self._curve_pen(curve), self.series_styles.get(curve.key, SeriesStyle()).label or curve.label)
                   for curve in self.series[:visible]]
        if visible < len(self.series):
            entries.append((None, tr("+ ещё {count}", "+ {count} more", count=len(self.series) - visible)))
        return entries, columns

    def _curve_pen(self, curve):
        appearance = self.series_styles.get(curve.key, SeriesStyle())
        color = appearance.color or PALETTE[curve.palette_index % len(PALETTE)]
        line_style = _PEN_STYLES[appearance.line_style or self.appearance.line_style]
        return QPen(QColor(color), self.appearance.line_width, line_style)

    def _draw_legend(self, painter, metrics, entries, columns, edge, top):
        width = (self.width() - 2 * edge) / columns
        for index, (pen, label) in enumerate(entries):
            x = edge + index % columns * width
            y = top + index // columns * (metrics.height() + 4)
            if pen is not None:
                painter.setPen(pen)
                painter.drawLine(QPointF(x, y + metrics.height() / 2), QPointF(x + 28, y + metrics.height() / 2))
            painter.setPen(QColor(theme_color("plot_text")))
            label = metrics.elidedText(label, Qt.TextElideMode.ElideRight, max(0, width - 45))
            painter.drawText(QPointF(x + 36, y + metrics.ascent()), label)
