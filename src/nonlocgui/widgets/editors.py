"""Qt forms for solver settings, material assignments and boundary conditions."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nonlocgui.i18n import tr
from nonlocgui.core.model import (
    FREQUENCY_FIELDS,
    Field,
    auxiliary_fields,
    boundary_fields,
    boundary_kinds,
    boundary_section,
    format_value,
    material_fields,
    material_from_db,
    model_fields,
    model_section,
    time_fields,
)
from nonlocgui.widgets.controls import InWindowComboBox as QComboBox
from nonlocgui.widgets.controls import default_text


_PHYSICS_LABELS = {"thermal": ("Тепло", "Heat transfer"), "mechanical": ("Механика", "Mechanics")}
_CHOICE_LABELS = {
    "none": ("Свободно", "Free"),
    "temperature": ("Температура", "Temperature"),
    "flux": ("Поток", "Heat flux"),
    "convection": ("Конвекция", "Convection"),
    "radiation": ("Излучение", "Radiation"),
    "combined": ("Комбинированное", "Combined"),
    "displacement": ("Перемещение", "Displacement"),
    "pressure": ("Давление", "Pressure"),
    "spring": ("Пружина", "Spring"),
    "constant": ("Константная", "Constant"),
    "polynomial": ("Полиномиальная", "Polynomial"),
    "exponential": ("Экспоненциальная", "Exponential"),
    "lp": ("Метрика Lₙ", "Lₙ metric"),
    "ellipse_with_rotation": ("Эллипс с радиальной ориентацией", "Radially oriented ellipse"),
}


def _choice_label(value):
    return tr(*_CHOICE_LABELS.get(value, (value, value)))


def _compact_combo():
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(5)
    combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    return combo


def _dict(value):
    return value if isinstance(value, dict) else {}


def _set_field(values, key, value):
    if value is None:
        values.pop(key, None)
    else:
        values[key] = value


def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if (widget := item.widget()) is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


def _scroll_page():
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(4, 4, 4, 4)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    body_layout = QVBoxLayout(body)
    scroll.setWidget(body)
    layout.addWidget(scroll)
    return page, body_layout


def _group(label, form):
    widget = QGroupBox(label)
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    QVBoxLayout(widget).addWidget(form)
    return widget


class _FormulaDialog(QDialog):
    def __init__(self, field, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Формула · {field}", "Expression · {field}", field=field.label))
        self.resize(540, 220)
        layout = QVBoxLayout(self)
        syntax = tr("Введи выражение. В этом поле доступны координаты {coordinates}. "
                    "Список аргументов для JSON подставляется автоматически. "
                    "Координата z, время t и значение решения u здесь не подставляются. "
                    "Для степени используй ^, для унарного минуса — ~.",
                    "Enter the expression. This field supports coordinates {coordinates}. "
                    "The argument list for JSON is added automatically. "
                    "Coordinate z, time t and solution value u are not passed to this field. "
                    "Use ^ for powers and ~ for unary minus.",
                    coordinates=", ".join(field.formula_variables))
        if any(sample.startswith("[") for sample in field.formula_examples):
            syntax += " " + tr("В списке JSON заключай формулы в двойные кавычки.",
                                "In a JSON list, enclose expressions in double quotes.")
        hint = QLabel(syntax)
        hint.setObjectName("fieldHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.editor = QLineEdit(text)
        self.editor.setAccessibleName(field.label)
        layout.addWidget(self.editor)
        layout.addWidget(QLabel(tr("Щёлкни по примеру, чтобы вставить его.", "Click an example to insert it.")))
        examples = QListWidget()
        examples.addItems(field.formula_examples)

        def insert(item):
            self.editor.setText(item.text())

        examples.itemClicked.connect(insert)
        examples.itemActivated.connect(insert)
        layout.addWidget(examples)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        apply.setText(tr("Применить", "Apply"))
        apply.setEnabled(bool(text.strip()))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Отмена", "Cancel"))
        self.editor.textChanged.connect(lambda value: apply.setEnabled(bool(value.strip())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.editor.setFocus()


class Form(QWidget):
    """Edit only the declared fields of an existing JSON object."""

    def __init__(self, fields, values, on_changed=None, parent=None):
        super().__init__(parent)
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.fields = tuple(fields)
        self.values = values
        self._on_changed = on_changed
        self.editors = {}
        for field in self.fields:
            if field.kind == "choice":
                editor = _compact_combo()
                editor.addItem("", None)
                for choice in field.choices:
                    editor.addItem(_choice_label(choice), choice)
                value = values.get(field.key)
                if value is not None and editor.findData(value) < 0:
                    editor.addItem(str(value), value)
                editor.setCurrentIndex(max(0, editor.findData(value)))
                editor.currentIndexChanged.connect(
                    lambda _, key=field.key, combo=editor: self._edit(key, combo.currentData()))
            else:
                editor = QLineEdit(field.editor_text(values.get(field.key)))
                if any(sample.startswith("[") for sample in field.formula_examples):
                    editor.setToolTip(tr("Число, выражение или список JSON. В списке заключай выражения в двойные кавычки.",
                                         "A number, an expression, or a JSON list. Quote expressions inside lists."))
                elif field.formula_examples:
                    editor.setToolTip(tr("Введи число или выражение от {coordinates}.",
                                         "Enter a number or an expression in {coordinates}.",
                                         coordinates=", ".join(field.formula_variables)))
                editor.textChanged.connect(
                    lambda text, field=field: self._edit(
                        field.key, field.parse_editor_text(text, self.values.get(field.key))))
                if field.formula_variables:
                    editor.editingFinished.connect(
                        lambda field=field, editor=editor: self._show_expression(field, editor))
            editor.setObjectName(field.key)
            self.editors[field.key] = editor
            label = QLabel(field.label + (" *" if field.required else ""))
            label.setWordWrap(True)
            layout.addRow(label)
            layout.addRow(self._with_formula_button(field, editor) if field.formula_examples else editor)
        self._refresh_defaults()

    def _with_formula_button(self, field, editor):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(editor, 1)
        button = QPushButton(tr("Формула…", "Expression…"))
        button.setAccessibleName(tr("Формула для поля {field}", "Expression for {field}", field=field.label))
        button.clicked.connect(lambda: self._open_formula(field, editor))
        layout.addWidget(button)
        return widget

    def _open_formula(self, field, editor):
        dialog = _FormulaDialog(field, field.editor_text(self.values.get(field.key)), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            editor.setText(dialog.editor.text())
            self._show_expression(field, editor)
        dialog.deleteLater()

    def _show_expression(self, field, editor):
        text = field.editor_text(self.values.get(field.key))
        if text != editor.text():
            with QSignalBlocker(editor):
                editor.setText(text)

    def _refresh_defaults(self):
        for field in self.fields:
            editor = self.editors[field.key]
            value = field.default_hint(self.values)
            if field.kind == "choice":
                label = tr("Не задано", "Unset") if value is None else default_text(_choice_label(value))
                editor.set_default_item_text(label)
                editor.setToolTip(editor.currentText())
            else:
                hint = "" if value is None else default_text(value)
                if not hint and field.formula_examples:
                    hint = tr("Число или формула", "Number or expression")
                editor.setPlaceholderText(hint)

    def _edit(self, key, value):
        _set_field(self.values, key, value)
        if self._on_changed is not None:
            self._on_changed()
        self._refresh_defaults()


class SettingsPage(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._project = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        page, self._fields = _scroll_page()
        layout.addWidget(page)

    def set_project(self, config):
        self._project = config
        _clear(self._fields)
        task = _dict(config.get("task"))
        dimension = task.get("dimension", 1)
        problem = task.get("problem", "thermal")
        analysis = task.get("analysis_type", "stationary")
        if analysis == "time_dependent":
            self._section(config, "time", tr("Шаги времени", "Time stepping"), time_fields(dimension))
        elif analysis == "time_harmonic":
            hint = QLabel(tr("Укажи список частот в Гц или заполни интервал и число делений.",
                             "Enter a list of frequencies in Hz or specify an interval and its number of divisions."))
            hint.setWordWrap(True)
            self._fields.addWidget(hint)
            self._section(config, "frequency", tr("Частоты", "Frequencies"), FREQUENCY_FIELDS)
        fields = auxiliary_fields(dimension, problem, analysis)
        if fields:
            iteration_hint = None
            if any(field.key == "tolerance" for field in fields):
                iteration_hint = tr(
                    "В стационарном 2D-тепле с излучением температура уточняется с линеаризацией излучения по Ньютону. "
                    "Сходимость проверяется по норме нелинейной невязки, делённой на максимум из 1 и нормы нагрузки. "
                    "На уровне машинного округления дополнительно требуется малая поправка температуры. "
                    "При исчерпании итераций расчёт завершается ошибкой.",
                    "In steady 2D heat transfer with radiation, temperature is updated using a Newton linearization "
                    "of radiation. Convergence uses the nonlinear residual norm divided by the larger of 1 and the load norm. "
                    "At floating-point accuracy, the temperature correction must also be small. "
                    "Reaching the iteration limit raises an error.",
                )
            self._section(config, "auxiliary", tr("Дополнительные параметры", "Additional settings"), fields,
                          hint=iteration_hint)
        self._section(config, "save", tr("Вывод", "Output"),
                      (Field("precision", ("Точность текстовых результатов", "Text output precision"),
                             "integer", fallback=6),))
        self._fields.addStretch()

    def retranslate(self):
        if self._project is not None:
            self.set_project(self._project)

    def _section(self, config, key, title, fields, *, hint=None):
        values = _dict(config.get(key))

        def save():
            config[key] = values
            self.changed.emit()

        group = _group(title, Form(fields, values, save))
        if hint is not None:
            description = QLabel(hint)
            description.setObjectName("fieldHint")
            description.setWordWrap(True)
            group.layout().insertWidget(0, description)
        self._fields.addWidget(group)

    def flush(self):
        """Fields are written immediately on edit."""


class _DatabasePicker(QDialog):
    def __init__(self, db, parent, *, dimension=2):
        super().__init__(parent)
        self.setWindowTitle(tr("База материалов", "Material library"))
        self.resize(590, 480)
        self.db = db
        self.fields = {field.key: field for size in (2, dimension)
                       for physics in ("thermal", "mechanical") for field in material_fields(size, physics)}
        young = self.fields["youngs_modulus" if dimension == 1 else "young_modulus"]
        self.fields.update({key: replace(young, key=key) for key in ("young_modulus", "youngs_modulus")})
        self.query = QLineEdit()
        self.query.setPlaceholderText(tr("Поиск по названию материала", "Search by material name"))
        self.names = QListWidget()
        self.origin = QLabel()
        self.origin.setObjectName("fieldHint")
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        self.new_material = QPushButton(tr("Новый…", "New…"))
        self.copy_material = QPushButton(tr("Создать копию…", "Create copy…"))
        self.edit_material = QPushButton(tr("Изменить…", "Edit…"))
        self.delete_material = QPushButton(tr("Удалить…", "Delete…"))
        actions = QHBoxLayout()
        for action in (self.new_material, self.copy_material, self.edit_material, self.delete_material):
            actions.addWidget(action)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Выбрать", "Select"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Отмена", "Cancel"))
        layout = QVBoxLayout(self)
        layout.addWidget(self.query)
        layout.addWidget(self.names, 1)
        layout.addLayout(actions)
        layout.addWidget(self.origin)
        layout.addWidget(self.preview)
        layout.addWidget(self.buttons)
        self.query.textChanged.connect(self._refresh)
        self.names.currentTextChanged.connect(self._show_material)
        self.names.itemDoubleClicked.connect(lambda _: self.accept())
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.new_material.clicked.connect(lambda: self._edit_entry(None))
        self.copy_material.clicked.connect(lambda: self._edit_entry(self.selected, copy=True))
        self.edit_material.clicked.connect(lambda: self._edit_entry(self.selected))
        self.delete_material.clicked.connect(self._delete_entry)
        self._refresh("")

    @property
    def selected(self):
        item = self.names.currentItem()
        return item.text() if item is not None else None

    def _refresh(self, query, selected=None):
        names = self.db.search(query.strip())
        self.names.clear()
        self.names.addItems(names)
        self.names.setCurrentRow(names.index(selected) if selected in names else 0)
        self._show_material(self.selected or "")

    def _show_material(self, name):
        entry = self.db.get(name) if name else None
        builtin = entry is not None and self.db.is_builtin(name)
        personal = entry is not None and not builtin
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(entry is not None)
        self.copy_material.setEnabled(entry is not None)
        self.edit_material.setEnabled(personal)
        self.delete_material.setEnabled(personal)
        if builtin:
            self.origin.setText(tr("Справочный материал · только для чтения", "Reference material · read only"))
        elif personal:
            self.origin.setText(tr("Личная база", "Personal library"))
        else:
            self.origin.clear()
        lines = []
        for key, value in (entry or {}).items():
            if isinstance(value, dict):
                continue
            field = self.fields.get(key)
            lines.append(f"{field.label} = {field.editor_text(value)}" if field else f"{key} = {format_value(value)}")
        self.preview.setText("\n".join(lines))

    def _edit_entry(self, name, *, copy=False):
        if name is not None and self.db.is_builtin(name) and not copy:
            return
        values = self.db.get(name) if name is not None else {}
        if values is None:
            return
        previous = None if copy else name
        young_key = "young_modulus" if "young_modulus" in values else "youngs_modulus"
        fields = tuple(replace(field, required=False) for key, field in self.fields.items()
                       if key not in ("young_modulus", "youngs_modulus") or key == young_key)
        dialog = _PersonalMaterialEditor(self.db, fields, values, previous, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.query.clear()
            self._refresh("", dialog.saved_name)
        dialog.deleteLater()

    def _delete_entry(self):
        name = self.selected
        if name is None or self.db.is_builtin(name):
            return
        title = tr("Удалить личный материал", "Delete personal material")
        question = tr("Удалить «{name}» из личной базы?", "Remove “{name}” from the personal library?", name=name)
        if QMessageBox.question(self, title, question) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.db.delete_personal(name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, title, str(error))
            return
        self._refresh(self.query.text())


class _PersonalMaterialEditor(QDialog):
    def __init__(self, db, fields, values, previous, parent):
        super().__init__(parent)
        self.db, self.values, self.previous = db, values, previous
        self.saved_name = None
        self.setWindowTitle(tr("Личный материал", "Personal material"))
        self.resize(490, 570)
        page, body = _scroll_page()
        self.name = QLineEdit(previous or "")
        self.name.setObjectName("personalMaterialName")
        name_label = QLabel(tr("Название", "Name"))
        name_label.setBuddy(self.name)
        body.addWidget(name_label)
        body.addWidget(self.name)
        body.addWidget(Form(fields, self.values))
        body.addStretch()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(tr("Сохранить", "Save"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Отмена", "Cancel"))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(page)
        layout.addWidget(self.buttons)

    def _save(self):
        try:
            self.saved_name = self.db.save_personal(self.name.text(), self.values, previous_name=self.previous)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, self.windowTitle(), str(error))
            return
        self.accept()


class AssignmentsPage(QWidget):
    changed = Signal()
    boundary_defaults_added = Signal(str, str, int, object)
    material_selected = Signal(object)
    boundary_selected = Signal(str)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.config = {}
        self.mesh = None
        self.tabs = QTabWidget()
        material_page, self._material_fields = _scroll_page()
        boundary_page, self._boundary_fields = _scroll_page()
        self.material_selector = _compact_combo()
        self.boundary_selector = _compact_combo()
        self.material_label = QLabel()
        self.boundary_label = QLabel()
        self.database_button = QPushButton()
        self._material_fields.parentWidget().setObjectName("materialFields")
        material_header = QHBoxLayout()
        material_header.addWidget(self.material_label)
        material_header.addWidget(self.material_selector, 1)
        material_page.layout().insertLayout(0, material_header)
        material_page.layout().insertWidget(1, self.database_button)
        boundary_header = QHBoxLayout()
        boundary_header.addWidget(self.boundary_label)
        boundary_header.addWidget(self.boundary_selector, 1)
        boundary_page.layout().insertLayout(0, boundary_header)
        self.tabs.addTab(material_page, "")
        self.tabs.addTab(boundary_page, "")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)
        self.material_selector.currentIndexChanged.connect(self._material_selection_changed)
        self.boundary_selector.currentIndexChanged.connect(self._boundary_selection_changed)
        self.database_button.clicked.connect(self._choose_database_material)
        self.retranslate()

    @property
    def dimension(self):
        return self.config.get("task", {}).get("dimension", 1)

    @property
    def problem(self):
        return self.config.get("task", {}).get("problem", "thermal")

    @property
    def physics(self):
        return ("thermal", "mechanical") if self.problem == "thermomechanical" else (self.problem,)

    def set_project(self, config, mesh=None):
        old_material = self.material_selector.currentData()
        old_boundary = self.boundary_selector.currentData()
        if config is not self.config:
            old_material = old_boundary = None
        self.config, self.mesh = config, mesh
        if self.dimension == 1:
            materials = config.get("materials", [])
            material_items = [(tr("Сегмент {index}", "Segment {index}", index=index + 1), index)
                              for index in range(len(materials))]
            boundary_items = [(tr("Левый конец", "Left end"), "left"), (tr("Правый конец", "Right end"), "right")]
        elif mesh is None:
            material_items, boundary_items = [], []
        else:
            labels = mesh.labels
            material_items = [(labels.get(key, key), key) for key in mesh.regions]
            assigned = {index for cells in mesh.regions.values() for index in cells}
            if len(assigned) < len(mesh.cells):
                material_items.append((tr("Неразмеченная область (DEFAULT)", "Unassigned region (DEFAULT)"), "DEFAULT"))
            boundary_items = [(labels.get(key, key), key) for key in mesh.boundaries]
        self._fill_selector(self.material_selector, material_items, old_material)
        self._fill_selector(self.boundary_selector, boundary_items, old_boundary)
        self._show_material_form()
        self._show_boundary_form()

    def retranslate(self):
        self.tabs.setTabText(0, tr("Материалы", "Materials"))
        self.tabs.setTabText(1, tr("ГУ", "Boundaries"))
        self.tabs.setTabToolTip(0, tr("Материалы и нелокальность", "Materials and nonlocal models"))
        self.tabs.setTabToolTip(1, tr("Граничные условия", "Boundary conditions"))
        self.material_label.setText(tr("Область", "Region"))
        self.boundary_label.setText(tr("Граница", "Boundary"))
        self.database_button.setText(tr("База материалов…", "Material library…"))
        self.database_button.setToolTip(tr("Выбрать материал из базы", "Choose a material from the library"))
        self.set_project(self.config, self.mesh)

    def _material_selection_changed(self):
        self._show_material_form()
        key = self.material_selector.currentData()
        if key is not None:
            self.material_selected.emit(key)

    def _boundary_selection_changed(self):
        self._show_boundary_form()
        key = self.boundary_selector.currentData()
        if isinstance(key, str):
            self.boundary_selected.emit(key)

    @staticmethod
    def _fill_selector(combo, items, selected):
        with QSignalBlocker(combo):
            combo.clear()
            for text, key in items:
                combo.addItem(text, key)
            combo.setCurrentIndex(max(0, combo.findData(selected)) if combo.count() else -1)

    def show_material(self, key):
        return self._select(self.material_selector, key, 0)

    def show_boundary(self, key):
        return self._select(self.boundary_selector, key, 1)

    def _select(self, combo, key, tab):
        index = combo.findData(key)
        if index < 0:
            return False
        combo.setCurrentIndex(index)
        self.tabs.setCurrentIndex(tab)
        return True

    def _material(self, key):
        materials = self.config.get("materials", [] if self.dimension == 1 else {})
        if self.dimension == 1:
            return _dict(materials[key])
        return _dict(materials.get(key))

    def _save_material(self, key, material):
        if self.dimension == 1:
            self.config["materials"][key] = material
        else:
            self.config.setdefault("materials", {})[key] = material
        self.changed.emit()

    def _show_material_form(self):
        _clear(self._material_fields)
        key = self.material_selector.currentData()
        self.database_button.setEnabled(key is not None)
        if key is None:
            hint = QLabel(tr("Добавь сегмент или загрузи сетку.", "Add a segment or load a mesh."))
            hint.setWordWrap(True)
            self._material_fields.addWidget(hint)
            self._material_fields.addStretch()
            return
        material = self._material(key)
        values = _dict(material.get("physical"))
        catalog_name = material.get("$db_ref")
        if catalog_name:
            catalog = QLabel(tr("Материал из базы · {name}", "Material from library · {name}", name=catalog_name))
            catalog.setTextFormat(Qt.TextFormat.PlainText)
            catalog.setWordWrap(True)
            self._material_fields.addWidget(catalog)

        def save_physical():
            material["physical"] = values
            self._save_material(key, material)

        analysis = self.config["task"]["analysis_type"]
        physical_form = Form(material_fields(self.dimension, self.problem, analysis), values, save_physical)
        self._material_fields.addWidget(_group(tr("Физические параметры", "Physical properties"), physical_form))
        for physics in self.physics:
            specific = f"{physics}_model"
            section = specific if specific in material else model_section(self.problem, physics)
            current = material.get(section, material.get("model", {}))
            model = deepcopy(_dict(current))

            def save_model(section=section, model=model):
                if model:
                    model.setdefault("local_weight", 1)
                    model.setdefault("nonlocal_radius", 0)
                    material[section] = model
                else:
                    material.pop(section, None)
                self._save_material(key, material)

            title = tr("Нелокальная модель", "Nonlocal model")
            if len(self.physics) == 2:
                title += " · " + tr(*_PHYSICS_LABELS[physics])
            self._material_fields.addWidget(_group(title, Form(model_fields(self.dimension), model, save_model)))
        self._material_fields.addStretch()

    def _choose_database_material(self):
        key = self.material_selector.currentData()
        if key is None:
            return
        dialog = _DatabasePicker(self.db, self, dimension=self.dimension)
        if dialog.exec() != QDialog.DialogCode.Accepted or (name := dialog.selected) is None:
            return
        entry = self.db.get(name)
        if entry is None:
            return
        material = self._material(key)
        physical = _dict(material.get("physical"))
        physical.update(material_from_db(entry, self.dimension, self.problem))
        material["physical"] = physical
        material["$db_ref"] = name
        for physics in self.physics:
            source = entry.get(f"{physics}_model")
            if source is None:
                source = entry.get("model")
            if source is None and self.problem == "thermomechanical" and physics == "mechanical":
                source = entry.get("thermal_model")
            if not isinstance(source, dict):
                continue
            specific = f"{physics}_model"
            section = specific if specific in material else model_section(self.problem, physics)
            values = deepcopy(source)
            if self.dimension == 1:
                for radius in ("nonlocal_radius", "search_radius"):
                    if isinstance(values.get(radius), list):
                        values.pop(radius)
                allowed = {field.key for field in model_fields(1)}
                values = {key: value for key, value in values.items() if key in allowed}
                if "nonlocal_radius" not in values:
                    continue
            values.setdefault("local_weight", 1)
            values.setdefault("nonlocal_radius", 0)
            material[section] = values
        self._save_material(key, material)
        self._show_material_form()

    def _show_boundary_form(self):
        _clear(self._boundary_fields)
        name = self.boundary_selector.currentData()
        if name is None:
            hint = QLabel(tr("На сетке пока нет именованных границ.", "The mesh has no named boundaries yet."))
            hint.setWordWrap(True)
            self._boundary_fields.addWidget(hint)
        else:
            for physics in self.physics:
                section = boundary_section(self.problem, physics)
                boundaries = _dict(self.config.get(section))
                condition = boundaries.get(name)
                widget = QWidget()
                layout = QVBoxLayout(widget)
                if self.dimension == 2 and physics == "mechanical":
                    components = list(condition) if isinstance(condition, list) and len(condition) == 2 else [None, None]
                    for axis, component_name in enumerate(("X", "Y")):
                        label = tr("Компонента {axis}", "{axis} component", axis=component_name)
                        current = _dict(components[axis])
                        kind = next((key for key in ("displacement", "pressure") if key in current), "none")

                        def save_component(_, values, defaults=None, index=axis, values_by_axis=components,
                                           target=boundaries, section=section):
                            values_by_axis[index] = values or None
                            self._save_boundary(section, target, name, values_by_axis if any(values_by_axis) else None)
                            if defaults:
                                self.boundary_defaults_added.emit(section, name, index, defaults)

                        component = self._boundary_editor(physics, kind, current, save_component)
                        layout.addWidget(_group(label, component))
                else:
                    current = _dict(condition)
                    kind = current.get("kind", "none" if self.dimension == 2 else "")

                    def save_condition(new_kind, values, defaults=None, target=boundaries, section=section):
                        result = {"kind": new_kind, **values} if new_kind != "none" else None
                        self._save_boundary(section, target, name, result)
                        if defaults:
                            self.boundary_defaults_added.emit(section, name, -1, {"kind": new_kind, **defaults})

                    layout.addWidget(self._boundary_editor(physics, kind, current, save_condition))
                self._boundary_fields.addWidget(_group(tr(*_PHYSICS_LABELS[physics]), widget))
        self._boundary_fields.addStretch()

    def _save_boundary(self, section, target, key, value):
        _set_field(target, key, value)
        self.config[section] = target
        self.changed.emit()

    def _boundary_editor(self, physics, kind, current, save):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        selector = _compact_combo()
        choices = boundary_kinds(self.dimension, physics)
        if kind not in choices:
            selector.addItem(tr("Выбери тип граничного условия", "Select a boundary condition type"), "")
        for name in choices:
            selector.addItem(_choice_label(name), name)
        selector.setCurrentIndex(max(0, selector.findData(kind)))
        layout.addWidget(selector)
        fields_layout = QVBoxLayout()
        layout.addLayout(fields_layout)
        known = {field.key for name in choices for field in boundary_fields(self.dimension, physics, name)}
        metadata = {key: value for key, value in current.items() if key not in known and key != "kind"}
        initial = dict(current)
        initial.pop("kind", None)
        values = initial

        def refresh(new_kind):
            _clear(fields_layout)
            fields = boundary_fields(self.dimension, physics, new_kind)
            if fields:
                fields_layout.addWidget(Form(fields, values, lambda: save(new_kind, values)))

        def change_kind(_):
            nonlocal values
            new_kind = selector.currentData()
            if not new_kind:
                return
            defaults = {}
            if new_kind == "none":
                values = {}
            else:
                fields = boundary_fields(self.dimension, physics, new_kind)
                defaults = {field.key: field.default for field in fields if field.required and field.key not in values}
                values = {**metadata, **{
                    field.key: values.get(field.key, field.default)
                    for field in fields if field.required or field.key in values
                }}
            refresh(new_kind)
            save(new_kind, values, defaults)

        selector.currentIndexChanged.connect(change_kind)
        refresh(kind)
        return widget

    def flush(self):
        """Fields are written immediately on edit."""
