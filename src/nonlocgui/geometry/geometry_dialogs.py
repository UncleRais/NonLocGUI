"""Modal editing of valid geometry objects before committing a draft change."""

from dataclasses import replace
from math import isfinite

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

from nonlocgui.geometry.mesh import Shape, combine_shapes, validate_shape
from nonlocgui.i18n import tr
from nonlocgui.widgets.controls import InWindowComboBox


SHAPE_KINDS = (("circle", "Круг", "Circle"), ("rectangle", "Прямоугольник", "Rectangle"))
OPERATIONS = (
    ("intersection", "Пересечение", "Intersection"),
    ("union", "Сложение", "Union"),
    ("difference", "Вычитание", "Difference"),
    ("symmetric_difference", "Симметрическая разность", "Symmetric difference"),
)


class _ChoiceDialog(QDialog):
    def __init__(self, title, choices, parent):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        for key, ru, en in choices:
            button = QPushButton(tr(ru, en))
            button.setObjectName(key)
            button.clicked.connect(lambda _checked=False, key=key: self._choose(key))
            layout.addWidget(button)
        cancel = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        cancel.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Отмена", "Cancel"))
        cancel.rejected.connect(self.reject)
        layout.addWidget(cancel)

    def _choose(self, key):
        self.choice = key
        self.accept()


class ShapeKindDialog(_ChoiceDialog):
    def __init__(self, parent):
        super().__init__(tr("Добавить фигуру", "Add shape"), SHAPE_KINDS, parent)


class OperationKindDialog(_ChoiceDialog):
    def __init__(self, parent):
        super().__init__(tr("Операции", "Operations"), OPERATIONS, parent)


def _validate_name(name, figures, previous=None):
    name = name.strip()
    if not name:
        raise ValueError(tr("Введите имя фигуры.", "Enter a shape name."))
    if any(shape is not previous and shape.name.casefold() == name.casefold() for shape in figures):
        raise ValueError(tr("Фигура с таким именем уже существует.", "A shape with this name already exists."))
    return name


def _buttons(dialog, layout):
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Сохранить", "Save"))
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Отмена", "Cancel"))
    buttons.accepted.connect(dialog._accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)


class ShapeDialog(QDialog):
    def __init__(self, shape, figures, parent, *, creating=False):
        super().__init__(parent)
        self.shape = shape
        self.figures = figures
        self.previous = None if creating else shape
        self.setWindowTitle(tr("Параметры фигуры", "Shape properties"))
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(shape.name)
        self.name.setObjectName("shapeName")
        form.addRow(tr("Имя", "Name"), self.name)
        self.editors = {}
        if shape.kind in ("circle", "annulus"):
            fields = (("x", "Центр x, м", "Center x, m"), ("y", "Центр y, м", "Center y, m"),
                      ("width", "Радиус, м", "Radius, m"), ("inner_radius", "Внутренний радиус, м", "Inner radius, m"))
        elif shape.kind == "rectangle":
            fields = (("x", "Левая нижняя вершина x, м", "Lower-left x, m"),
                      ("y", "Левая нижняя вершина y, м", "Lower-left y, m"),
                      ("width", "Ширина, м", "Width, m"), ("height", "Высота, м", "Height, m"),
                      ("angle", "Поворот против часовой стрелки, °", "Counterclockwise angle, °"))
        else:
            fields = (("x", "Смещение x, м", "Translation x, m"), ("y", "Смещение y, м", "Translation y, m"),
                      ("angle", "Поворот против часовой стрелки, °", "Counterclockwise angle, °"))
        for key, ru, en in fields:
            editor = QLineEdit(f"{getattr(shape, key):.12g}")
            editor.setObjectName(key)
            editor.setEnabled(not shape.locked)
            self.editors[key] = editor
            form.addRow(tr(ru, en), editor)
        layout.addLayout(form)
        if shape.kind in ("circle", "annulus"):
            hint = tr("Внутренний радиус 0 задаёт сплошной круг.", "An inner radius of 0 creates a solid circle.")
        else:
            hint = tr("Поворот выполняется вокруг центра габаритов исходных фигур.",
                      "Rotation is about the center of the operand bounds.")
            if shape.kind == "rectangle":
                hint = tr("Координаты вершины задаются до поворота. Поворот выполняется вокруг центра.",
                          "The vertex coordinates refer to the unrotated rectangle. Rotation is about its center.")
        if shape.locked:
            hint = tr("Чтобы изменить положение и размеры, откройте замок в списке фигур.",
                      "Unlock this shape in the list to change its position and dimensions.")
        note = QLabel(hint)
        note.setWordWrap(True)
        note.setObjectName("fieldHint")
        layout.addWidget(note)
        self.error = QLabel()
        self.error.setObjectName("geometryError")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        _buttons(self, layout)

    def _accept(self):
        try:
            name = _validate_name(self.name.text(), self.figures, self.previous)
            values = {}
            for key, editor in self.editors.items():
                if editor.isEnabled():
                    try:
                        values[key] = float(editor.text().strip().replace(",", "."))
                    except ValueError:
                        raise ValueError(tr("Введите числа для всех параметров фигуры.",
                                            "Enter numbers for all shape parameters.")) from None
            candidate = replace(self.shape, name=name, **values)
            if any(not isfinite(value) for value in values.values()):
                raise ValueError(tr("Параметры фигуры должны быть конечными числами.",
                                    "Shape parameters must be finite numbers."))
            if candidate.kind == "rectangle" and (candidate.width <= 0 or candidate.height <= 0):
                raise ValueError(tr("Ширина и высота должны быть больше нуля.", "Width and height must be positive."))
            if candidate.kind in ("circle", "annulus") and not 0 <= candidate.inner_radius < candidate.width:
                raise ValueError(tr("Радиус должен быть положительным, внутренний радиус — от нуля до внешнего радиуса.",
                                    "The outer radius must be positive. The inner radius must be nonnegative and smaller."))
            validate_shape(candidate)
        except ValueError as error:
            self.error.setText(str(error))
            return
        self.shape = candidate
        self.accept()


class BooleanDialog(QDialog):
    def __init__(self, operation, figures, name, parent):
        super().__init__(parent)
        self.operation, self.figures = operation, tuple(figures)
        self.shape = None
        self.setWindowTitle(next(tr(ru, en) for key, ru, en in OPERATIONS if key == operation))
        self.setMinimumWidth(370)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.first, self.second = InWindowComboBox(), InWindowComboBox()
        for selector in (self.first, self.second):
            for index, shape in enumerate(figures):
                selector.addItem(shape.name, index)
        self.second.setCurrentIndex(1)
        self.result_name = QLineEdit(name)
        form.addRow(tr("Первый аргумент", "First operand"), self.first)
        form.addRow(tr("Второй аргумент", "Second operand"), self.second)
        form.addRow(tr("Результат", "Result"), self.result_name)
        layout.addLayout(form)
        if operation == "difference":
            hint = QLabel(tr("Из первого аргумента вычитается второй.", "Subtract the second operand from the first."))
            hint.setObjectName("fieldHint")
            layout.addWidget(hint)
        self.error = QLabel()
        self.error.setObjectName("geometryError")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        _buttons(self, layout)

    def _accept(self):
        try:
            name = _validate_name(self.result_name.text(), self.figures)
            first, second = self.first.currentData(), self.second.currentData()
            if first is None or second is None or first == second:
                raise ValueError(tr("Выберите две разные фигуры.", "Select two different shapes."))
            self.shape = combine_shapes(self.figures[first], self.figures[second], self.operation, name)
        except (ValueError, RuntimeError) as error:
            self.error.setText(str(error))
            return
        self.accept()
