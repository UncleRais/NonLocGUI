"""Geometry, mesh generation, and interactive group marking."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from nonlocgui.geometry.geometry_dialogs import BooleanDialog, OperationKindDialog, ShapeDialog, ShapeKindDialog
from nonlocgui.geometry.mesh import Shape, generate_mesh, load_mesh, save_su2
from nonlocgui.i18n import tr
from nonlocgui.widgets.canvas import MeshCanvas, exterior_edges
from nonlocgui.widgets.controls import InWindowComboBox as QComboBox
from nonlocgui.widgets.controls import button, default_text


_ORDERS = (
    (1, "Линейный", "Linear"), (2, "Квадратичный", "Quadratic"), (3, "Кубический", "Cubic"),
    (4, "4-й порядок", "4th order"), (5, "5-й порядок", "5th order"),
)
_MARK_MODES = (("cell", "Области материалов", "Material regions"), ("edge", "Границы для ГУ", "Boundary groups"))
_VIEW_MODES = (("geometry", "Эскиз геометрии", "Geometry draft"), ("mesh", "Расчётная сетка", "Computational mesh"))


def _row(*widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return table


class MeshPage(QWidget):
    changed = Signal()
    segment_added = Signal(int)
    segment_removed = Signal(int)
    material_requested = Signal(object)
    boundary_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.config = {}
        self.mesh = None
        self.selection = []
        self.selected_group = ""
        self._texts = []
        self._highlighted_segment = None
        self._highlighted_endpoint = None
        self._geometry_tools_active = False
        self._generated_mesh = None
        self._generated_spec = None
        self._figures = []
        self._geometry_refresh = QTimer(self)
        self._geometry_refresh.setSingleShot(True)
        self._geometry_refresh.timeout.connect(self._geometry_changed)
        self.canvas = MeshCanvas()
        self.canvas.picked.connect(self._picked)
        self.canvas.geometry_selected.connect(self._canvas_shape_selected)
        self.canvas.geometry_changed.connect(self._canvas_shape_changed)
        self.canvas.segment_boundary_picked.connect(self._segment_boundary_picked)
        self.editors = QStackedWidget()
        self.editors.addWidget(self._segments_editor())
        self.editors.addWidget(self._geometry_editor())
        layout = QVBoxLayout(self)
        layout.addWidget(self.editors, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.retranslate()

    def _text(self, widget, ru, en, setter="setText"):
        update = getattr(widget, setter)
        self._texts.append((update, ru, en))
        update(tr(ru, en))
        return widget

    def _button(self, ru, en, callback):
        return self._text(button("", callback), ru, en)

    @staticmethod
    def _fill_combo(combo, choices):
        for key, ru, en in choices:
            combo.addItem(tr(ru, en), key)

    @staticmethod
    def _translate_combo(combo, choices):
        with QSignalBlocker(combo):
            for index, (_, ru, en) in enumerate(choices):
                combo.setItemText(index, tr(ru, en))

    def retranslate(self):
        for update, ru, en in self._texts:
            update(tr(ru, en))
        self.segments.setHorizontalHeaderLabels((tr("Длина, м", "Length, m"), tr("Элементы", "Elements")))
        self._translate_combo(self.order, ((None, "", ""),) + _ORDERS)
        self._refresh_order_defaults()
        self._translate_combo(self.mark_mode, _MARK_MODES)
        self._translate_combo(self.preview_mode, _VIEW_MODES)
        self._refresh_shape_list(self._selected_shape_row())
        dimension = self.config.get("task", {}).get("dimension")
        if dimension == 1:
            self._segment_summary(self._valid_segments())
        elif dimension == 2:
            if self._previewing_geometry():
                self._show_geometry(fit=False)
            else:
                self._mesh_summary()
        else:
            self.summary.setText(tr("Сетка ещё не задана.", "No mesh has been set."))

    def _segments_editor(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.segments = _table(("", ""))
        self.segments.itemChanged.connect(self._segment_changed)
        self.segments.cellDoubleClicked.connect(lambda row, _col: self.material_requested.emit(row))
        hint = self._text(QLabel(), "Задайте длину и число элементов каждого сегмента.",
                          "Enter the length and element count for each segment.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self.segments)
        layout.addLayout(_row(self._button("Добавить", "Add", self._add_segment),
                              self._button("Удалить", "Remove", self._remove_segment)))
        self.order = QComboBox()
        self.quadrature = QComboBox()
        self.order.addItem("", None)
        self.quadrature.addItem("", None)
        self._fill_combo(self.order, _ORDERS)
        for i, _, _ in _ORDERS:
            self.quadrature.addItem(str(i), i)
        self.order.currentIndexChanged.connect(self._set_orders)
        self.quadrature.currentIndexChanged.connect(self._set_orders)
        orders = QFormLayout()
        orders.addRow(self._text(QLabel(), "Конечный элемент", "Finite element"), self.order)
        orders.addRow(self._text(QLabel(), "Порядок квадратуры", "Quadrature order"), self.quadrature)
        layout.addLayout(orders)
        return page

    def _geometry_editor(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(_row(self._button("Импорт SU2 / MSH", "Import SU2 / MSH", self._import_mesh),
                              self._button("Сохранить SU2", "Save SU2", self._export_mesh)))
        self.preview_mode = QComboBox()
        self._fill_combo(self.preview_mode, _VIEW_MODES)
        self.preview_mode.currentIndexChanged.connect(self._preview_changed)
        layout.addWidget(self.preview_mode)
        group = self._text(QGroupBox(), "Геометрия", "Geometry", "setTitle")
        controls = QVBoxLayout(group)
        self.shapes = QTreeWidget()
        self.shapes.setObjectName("geometryShapes")
        self.shapes.setColumnCount(2)
        self.shapes.setHeaderHidden(True)
        self.shapes.setRootIsDecorated(False)
        self.shapes.header().setStretchLastSection(False)
        self.shapes.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.shapes.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.shapes.setColumnWidth(1, 36)
        self.shapes.itemDoubleClicked.connect(lambda _item, column: self._edit_shape() if column == 0 else None)
        self.shapes.currentItemChanged.connect(self._shape_selection_changed)
        controls.addWidget(self.shapes)
        self.add_shape_button = self._button("Добавить фигуру", "Add shape", self._add_shape)
        self.add_shape_button.setObjectName("addShape")
        self.operations_button = self._button("Операции", "Operations", self._apply_operation)
        self.operations_button.setObjectName("geometryOperations")
        controls.addLayout(_row(self.add_shape_button, self.operations_button))
        self.remove_shape_button = self._button("Удалить фигуру", "Remove shape", self._remove_shape)
        controls.addWidget(self.remove_shape_button)
        self.mesh_size = QLineEdit("0.1")
        self.mesh_size.textChanged.connect(self._queue_geometry_refresh)
        size_form = QFormLayout()
        size_form.addRow(self._text(QLabel(), "Размер элемента, м", "Element size, m"), self.mesh_size)
        controls.addLayout(size_form)
        geometry_hint = self._text(
            QLabel(),
            "Двойной клик по имени открывает параметры. Открытый замок разрешает перемещение и поворот. Shift задаёт шаг поворота 15°.",
            "Double-click a name to edit properties. Unlock a shape to move or rotate it. Hold Shift for 15° rotation steps.",
        )
        geometry_hint.setWordWrap(True)
        controls.addWidget(geometry_hint)
        controls.addWidget(self._button("Построить сетку", "Generate mesh", self._generate))
        layout.addWidget(group)
        layout.addWidget(self._button("Вписать в окно", "Fit view", self._fit_view))
        self.marking = self._text(QGroupBox(), "Разметка на сетке", "Mesh groups", "setTitle")
        mark_layout = QVBoxLayout(self.marking)
        self.mark_mode = QComboBox()
        self._fill_combo(self.mark_mode, _MARK_MODES)
        self.mark_mode.currentIndexChanged.connect(self._change_mark_mode)
        mark_layout.addWidget(self.mark_mode)
        hint = self._text(QLabel(),
                          "Клик выбирает группу, рамка — элементы. Shift дополняет выбор. Колесо масштабирует, средняя кнопка перемещает сетку.",
                          "Click a group or drag a box around elements. Shift adds to the selection. Scroll to zoom and use the middle button to pan.")
        hint.setWordWrap(True)
        mark_layout.addWidget(hint)
        mark_layout.addLayout(_row(self._button("Назвать / создать группу", "Name / create group", self._assign),
                                  self._button("Назначить…", "Assign…", self._edit_group)))
        layout.addWidget(self.marking)
        return page

    def set_project(self, config, mesh=None):
        self._geometry_refresh.stop()
        previous_mesh = self.mesh
        self.config, self.mesh = config, mesh
        self.selection, self.selected_group = [], ""
        self._highlighted_segment = self._highlighted_endpoint = None
        if config["task"]["dimension"] == 1:
            self.editors.setCurrentIndex(0)
            self._show_segments()
        else:
            self.editors.setCurrentIndex(1)
            if previous_mesh is not mesh or mesh is None:
                if mesh is not self._generated_mesh:
                    self._generated_mesh = self._generated_spec = None
                self._set_preview("mesh" if mesh is not None else "geometry")
            self._preview_changed()

    def set_geometry_tools_active(self, active):
        if self._geometry_tools_active == active:
            return
        was_previewing = self._previewing_geometry()
        self._geometry_tools_active = active
        if not active:
            self._geometry_refresh.stop()
        if self.config.get("task", {}).get("dimension") == 2 and was_previewing != self._previewing_geometry():
            self._preview_changed()

    def reset_geometry_draft(self):
        self._geometry_refresh.stop()
        with QSignalBlocker(self.mesh_size):
            self._figures.clear()
            self._refresh_shape_list()
            self.mesh_size.setText("0.1")
        self._generated_mesh = self._generated_spec = None

    @property
    def geometry_pending(self):
        if self.mesh is None or self.mesh is not self._generated_mesh:
            return False
        try:
            return self._geometry_spec() != self._generated_spec
        except ValueError:
            return True

    def _set_preview(self, mode):
        with QSignalBlocker(self.preview_mode):
            self.preview_mode.setCurrentIndex(self.preview_mode.findData(mode))

    def _previewing_geometry(self):
        return self._geometry_tools_active and self.preview_mode.currentData() == "geometry"

    def _preview_changed(self, *_args):
        if self._geometry_refresh.isActive():
            self._geometry_refresh.stop()
        geometry = self._previewing_geometry()
        self.marking.setEnabled(self.mesh is not None and not geometry)
        if geometry:
            self._show_geometry()
        else:
            self._show_mesh()

    def _fit_view(self):
        if self._previewing_geometry():
            self._show_geometry()
        else:
            self.canvas.fit_mesh()

    def _show_segments(self):
        materials = self.config.get("materials", [])
        self.segments.blockSignals(True)
        self.segments.setRowCount(len(materials))
        for row, segment in enumerate(materials):
            for col, key in enumerate(("length", "elements_count")):
                self.segments.setItem(row, col, QTableWidgetItem(str(segment.get(key, ""))))
        self.segments.blockSignals(False)
        orders = self.config.get("mesh", {})
        for key, combo in (("element_order", self.order), ("quadrature_order", self.quadrature)):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(self._order_number(orders[key]) if key in orders else 0)
        self._refresh_order_defaults()
        self._show_segment_preview()

    def _refresh_order_defaults(self):
        with QSignalBlocker(self.order), QSignalBlocker(self.quadrature):
            self.order.set_default_item_text(default_text(tr("Линейный", "Linear")))
            self.quadrature.set_default_item_text(default_text(self.order.currentData() or 1))

    @staticmethod
    def _order_number(value):
        names = {"linear": 1, "quadratic": 2, "cubic": 3, "quartic": 4, "quintic": 5}
        return value if isinstance(value, int) and 1 <= value <= 5 else names.get(value, 1)

    def _show_segment_preview(self):
        valid = self._valid_segments()
        materials = self.config["materials"]
        self.canvas.show_segments(materials if valid else [], self.order.currentData() or 1,
                                  segment=self._highlighted_segment, endpoint=self._highlighted_endpoint)
        self._segment_summary(valid)

    def _valid_segments(self):
        return all(isinstance(seg.get("length"), (float, int)) and seg["length"] > 0
                   and isinstance(seg.get("elements_count"), int) and seg["elements_count"] > 0
                   for seg in self.config["materials"])

    def _segment_summary(self, valid):
        self.summary.setText(
            tr("Сегментов: {count}", "Segments: {count}", count=len(self.config["materials"])) if valid
            else tr("Проверьте длины и число элементов.", "Check segment lengths and element counts.")
        )

    def _segment_changed(self, item):
        key, convert = ("length", float) if item.column() == 0 else ("elements_count", int)
        text = item.text().strip().replace(",", ".")
        try:
            value = convert(text)
            if not math.isfinite(value):
                value = text
        except (ValueError, OverflowError):
            value = text
        self.config["materials"][item.row()][key] = value
        self._show_segment_preview()
        self.changed.emit()

    def _add_segment(self):
        self.config["materials"].append({"length": 1.0, "elements_count": 20, "physical": {}})
        self.segment_added.emit(len(self.config["materials"]) - 1)
        self._show_segments()
        self.changed.emit()

    def _remove_segment(self):
        row = self.segments.currentRow()
        if row >= 0 and len(self.config["materials"]) > 1:
            del self.config["materials"][row]
            self.segment_removed.emit(row)
            self._show_segments()
            self.changed.emit()

    def _set_orders(self):
        orders = self.config.setdefault("mesh", {})
        for key, combo in (("element_order", self.order), ("quadrature_order", self.quadrature)):
            if combo.currentData() is None:
                orders.pop(key, None)
            else:
                orders[key] = combo.currentData()
        self._refresh_order_defaults()
        self._show_segment_preview()
        self.changed.emit()

    def _selected_shape_row(self):
        return self.shapes.indexOfTopLevelItem(self.shapes.currentItem())

    @staticmethod
    def _lock_icon(locked, palette):
        pixmap = QPixmap(22, 22)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(palette.windowText().color(), 1.8))
        painter.drawRoundedRect(5, 10, 12, 9, 2, 2)
        painter.drawArc(8 if locked else 12, 3, 8, 11, 0, 180 * 16)
        painter.drawLine(11, 13, 11, 16)
        painter.end()
        return QIcon(pixmap)

    def _refresh_shape_list(self, selected=-1):
        with QSignalBlocker(self.shapes):
            self.shapes.clear()
            for row, shape in enumerate(self._figures):
                item = QTreeWidgetItem((shape.name, ""))
                item.setToolTip(0, tr("Двойной клик — параметры фигуры", "Double-click to edit shape properties"))
                self.shapes.addTopLevelItem(item)
                lock = QToolButton()
                lock.setObjectName("shapeLock")
                lock.setAutoRaise(True)
                lock.setFixedSize(28, 24)
                lock.setIcon(self._lock_icon(shape.locked, self.palette()))
                lock.setToolTip(tr("Открыть замок", "Unlock") if shape.locked else tr("Закрыть замок", "Lock"))
                lock.setAccessibleName(tr("Замок фигуры {name}", "Lock for {name}", name=shape.name))
                lock.clicked.connect(lambda _checked=False, index=row: self._toggle_shape_lock(index))
                self.shapes.setItemWidget(item, 1, lock)
            if 0 <= selected < len(self._figures):
                self.shapes.setCurrentItem(self.shapes.topLevelItem(selected))
        self.shapes.setFixedHeight(max(80, min(200, len(self._figures) * 28 + 4)))
        self.operations_button.setEnabled(len(self._figures) >= 2)
        self.remove_shape_button.setEnabled(0 <= selected < len(self._figures))

    def _new_shape_name(self, base):
        names = {shape.name.casefold() for shape in self._figures}
        number = 1
        while f"{base} {number}".casefold() in names:
            number += 1
        return f"{base} {number}"

    def _add_shape(self, _checked=False):
        choice = ShapeKindDialog(self)
        accepted = choice.exec() == QDialog.DialogCode.Accepted
        kind = choice.choice
        choice.deleteLater()
        if not accepted or kind is None:
            return
        base = tr("Круг", "Circle") if kind == "circle" else tr("Прямоугольник", "Rectangle")
        shape = Shape(kind, 0, 0, 1, 1 if kind == "rectangle" else 0, name=self._new_shape_name(base))
        dialog = ShapeDialog(shape, self._figures, self, creating=True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._figures.append(dialog.shape)
            self._refresh_shape_list(len(self._figures) - 1)
            self._geometry_changed(fit=True)
            self.changed.emit()
        dialog.deleteLater()

    def _edit_shape(self):
        row = self._selected_shape_row()
        if row < 0:
            return
        dialog = ShapeDialog(self._figures[row], self._figures, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._figures[row] = dialog.shape
            self._refresh_shape_list(row)
            self._geometry_changed(fit=True)
            self.changed.emit()
        dialog.deleteLater()

    def _remove_shape(self):
        row = self._selected_shape_row()
        if row >= 0:
            del self._figures[row]
            self._refresh_shape_list(min(row, len(self._figures) - 1))
            self._geometry_changed()
            self.changed.emit()

    def _toggle_shape_lock(self, row):
        self._figures[row] = replace(self._figures[row], locked=not self._figures[row].locked)
        self._refresh_shape_list(row)
        if self._previewing_geometry():
            self._show_geometry(fit=False)

    def _apply_operation(self):
        if len(self._figures) < 2:
            return
        choice = OperationKindDialog(self)
        accepted = choice.exec() == QDialog.DialogCode.Accepted
        operation = choice.choice
        choice.deleteLater()
        if not accepted or operation is None:
            return
        dialog = BooleanDialog(operation, self._figures, self._new_shape_name(tr("Фигура", "Shape")), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            indices = {dialog.first.currentData(), dialog.second.currentData()}
            self._figures = [shape for index, shape in enumerate(self._figures) if index not in indices]
            self._figures.append(dialog.shape)
            self._refresh_shape_list(len(self._figures) - 1)
            self._geometry_changed(fit=True)
            self.changed.emit()
        dialog.deleteLater()

    def _shape(self, row):
        return self._figures[row]

    @staticmethod
    def _geometry_shape(shape):
        return replace(shape, locked=False, operands=tuple(MeshPage._geometry_shape(child) for child in shape.operands))

    def _geometry_spec(self):
        return tuple(self._geometry_shape(shape) for shape in self._figures), float(self.mesh_size.text().replace(",", "."))

    def _show_geometry(self, *, fit=True):
        records = {row: (shape, shape.name) for row, shape in enumerate(self._figures)}
        self.canvas.show_geometry(records, self._selected_shape_row(), fit=fit)
        if self.geometry_pending:
            note = tr("Эскиз изменён. Постройте сетку заново, чтобы применить изменения.",
                      "The draft has changed. Regenerate the mesh to apply the changes.")
        else:
            note = tr("Фигур в эскизе: {count}. Для расчёта постройте сетку.",
                      "Shapes in the draft: {count}. Generate a mesh to use the draft.", count=len(records))
        self.summary.setText(note)

    def _queue_geometry_refresh(self, *_args):
        self._geometry_refresh.start(0)

    def _geometry_changed(self, *_args, fit=False):
        self._geometry_refresh.stop()
        if self.config.get("task", {}).get("dimension") != 2 or not self._geometry_tools_active:
            return
        was_previewing = self._previewing_geometry()
        self._set_preview("geometry")
        self.marking.setEnabled(False)
        self._show_geometry(fit=fit or not was_previewing)

    def _shape_selection_changed(self, *_args):
        self.remove_shape_button.setEnabled(self._selected_shape_row() >= 0)
        if self._previewing_geometry():
            self._show_geometry(fit=False)

    def _canvas_shape_selected(self, row):
        with QSignalBlocker(self.shapes):
            self.shapes.setCurrentItem(self.shapes.topLevelItem(row) if row >= 0 else None)
        self._shape_selection_changed()

    def _canvas_shape_changed(self, row, x, y, angle):
        shape = self._figures[row]
        if shape.locked:
            return
        self._figures[row] = replace(shape, x=x, y=y, angle=angle)
        self._geometry_changed()

    def _segment_boundary_picked(self, key):
        self.highlight_boundary(key)
        self.boundary_requested.emit(key)

    def _generate(self):
        try:
            shapes, mesh_size = self._geometry_spec()
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                mesh = generate_mesh(shapes, mesh_size)
            finally:
                QApplication.restoreOverrideCursor()
            self._generated_mesh, self._generated_spec = mesh, (shapes, mesh_size)
            self.set_project(self.config, mesh)
            self.changed.emit()
        except Exception as error:
            QMessageBox.warning(self, tr("Сетка", "Mesh"), str(error))

    def _import_mesh(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Открыть сетку", "Open mesh"), "",
                                              tr("Сетки (*.su2 *.msh)", "Meshes (*.su2 *.msh)"))
        if path:
            try:
                self.set_project(self.config, load_mesh(Path(path)))
                self.changed.emit()
            except Exception as error:
                QMessageBox.warning(self, tr("Импорт сетки", "Mesh import"), str(error))

    def _export_mesh(self):
        if self.mesh is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить сетку", "Save mesh"), "mesh.su2",
                                              tr("Сетка SU2 (*.su2)", "SU2 mesh (*.su2)"))
        if path:
            try:
                save_su2(self.mesh, Path(path).with_suffix(".su2"))
            except Exception as error:
                QMessageBox.warning(self, tr("Экспорт сетки", "Mesh export"), str(error))

    def _show_mesh(self, *, fit=True):
        self.canvas.show_mesh(self.mesh, self.selection, self.mark_mode.currentData(), fit=fit)
        self._mesh_summary()

    def _mesh_summary(self):
        if self.mesh is not None:
            summary = tr(
                "Узлов: {nodes}   Элементов: {cells}   Областей: {regions}   Границ: {edges}   Выбрано: {selected}",
                "Nodes: {nodes}   Elements: {cells}   Regions: {regions}   Boundaries: {edges}   Selected: {selected}",
                nodes=len(self.mesh.points), cells=len(self.mesh.cells), regions=len(self.mesh.regions),
                edges=len(self.mesh.boundaries), selected=len(self.selection),
            )
            if self.selected_group and self.mark_mode.currentData() == "edge":
                summary += " · " + tr("ГУ: {name}", "BC: {name}",
                                      name=self.mesh.labels.get(self.selected_group, self.selected_group))
            if self.geometry_pending:
                summary += " · " + tr("Эскиз изменён", "Draft has changed")
            self.summary.setText(summary)
        else:
            self.summary.setText(tr("Импортируйте или постройте 2D-сетку.", "Import or generate a 2D mesh."))

    def _change_mark_mode(self):
        self.selection, self.selected_group = [], ""
        self._show_mesh(fit=False)

    def _picked(self, group, selection):
        self.selection, self.selected_group = selection, group
        self.canvas.select(selection)
        self._mesh_summary()

    def _assign(self):
        if not self.selection or self.mesh is None:
            QMessageBox.information(self, tr("Разметка", "Mesh groups"),
                                    tr("Выберите группу кликом или выделите элементы рамкой.",
                                       "Click a group or drag a box around elements."))
            return
        cell_mode = self.mark_mode.currentData() == "cell"
        groups = self.mesh.regions if cell_mode else self.mesh.boundaries
        selected = set(self.selection)
        group = self.selected_group or next(
            (key for key, records in groups.items()
             if selected == {record if cell_mode else tuple(sorted(record[:2])) for record in records}), ""
        )
        name, ok = QInputDialog.getText(self, tr("Группа", "Group"), tr("Название", "Name"),
                                       text=self.mesh.labels.get(group, group))
        if not ok or not name.strip():
            return
        if not group:
            prefix = "region" if cell_mode else "boundary"
            index = 1
            while f"{prefix}_{index}" in self.mesh.regions or f"{prefix}_{index}" in self.mesh.boundaries:
                index += 1
            group = f"{prefix}_{index}"
            records = self.selection
            if not cell_mode:
                edges = exterior_edges(self.mesh.cells)
                edges.update((tuple(sorted(edge[:2])), edge) for group_edges in groups.values() for edge in group_edges)
                records = [edges[edge] for edge in self.selection]
            for key, values in list(groups.items()):
                remainder = [record for record in values
                             if (record if cell_mode else tuple(sorted(record[:2]))) not in selected]
                if remainder:
                    groups[key] = remainder
                else:
                    del groups[key]
            groups[group] = list(records)
        self.mesh.labels[group] = name.strip()
        self.selected_group = group
        self._show_mesh(fit=False)
        self.changed.emit()
        self._edit_group()

    def _edit_group(self):
        if not self.selected_group:
            return
        if self.mark_mode.currentData() == "cell":
            self.material_requested.emit(self.selected_group)
        else:
            self.boundary_requested.emit(self.selected_group)

    def highlight_material(self, key):
        if self.config.get("task", {}).get("dimension") == 1:
            self._highlighted_segment, self._highlighted_endpoint = key, None
            self._show_segment_preview()
        elif self.mesh is not None:
            indices = self.mesh.regions.get(key, [])
            if key == "DEFAULT":
                assigned = {index for region in self.mesh.regions.values() for index in region}
                indices = [index for index in range(len(self.mesh.cells)) if index not in assigned]
            self._highlight_group("cell", key if key in self.mesh.regions else "", indices)

    def highlight_boundary(self, key):
        if self.config.get("task", {}).get("dimension") == 1:
            self._highlighted_segment, self._highlighted_endpoint = None, key
            self._show_segment_preview()
        elif self.mesh is not None:
            edges = [tuple(sorted(edge[:2])) for edge in self.mesh.boundaries.get(key, ())]
            self._highlight_group("edge", key if key in self.mesh.boundaries else "", edges)

    def _highlight_group(self, mode, key, selection):
        if self._previewing_geometry():
            with QSignalBlocker(self.mark_mode):
                self.mark_mode.setCurrentIndex(self.mark_mode.findData(mode))
            self.selection, self.selected_group = selection, key
            return
        if self.mark_mode.currentData() == mode:
            self._picked(key, selection)
        else:
            with QSignalBlocker(self.mark_mode):
                self.mark_mode.setCurrentIndex(self.mark_mode.findData(mode))
            self.selection, self.selected_group = selection, key
            self._show_mesh(fit=False)
