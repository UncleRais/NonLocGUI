"""Browse bundled, editable example projects and choose one to solve."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QScrollArea, QSplitter, QVBoxLayout, QWidget,
)

from nonlocgui.i18n import tr


class ExamplesWindow(QDialog):
    def __init__(self, examples, parent):
        super().__init__(parent)
        self.examples = examples
        self.setWindowTitle(tr("Примеры NonLocFEM", "NonLocFEM Examples"))
        self.resize(940, 585)
        self.setMinimumSize(820, 420)
        layout = QVBoxLayout(self)
        split = QSplitter()
        self.items = QListWidget()
        self.items.setObjectName("examplesList")
        self.items.setMinimumWidth(220)
        self.items.setWordWrap(True)
        self.items.addItems([f"{index}. {example.title}" for index, example in enumerate(examples, 1)])
        split.addWidget(self.items)

        details = QWidget()
        body = QVBoxLayout(details)
        body.setContentsMargins(18, 10, 18, 10)
        self.title = self._text("exampleTitle")
        self.description = self._text()
        self.diagram = QLabel()
        self.diagram.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.materials = self._text()
        materials_title = self._text("exampleHeading")
        materials_title.setText(tr("Материалы", "Materials"))
        for widget in (self.title, self.description, self.diagram, materials_title, self.materials):
            body.addWidget(widget)
        body.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(details)
        split.addWidget(scroll)
        split.setStretchFactor(1, 1)
        split.setSizes([290, 630])
        layout.addWidget(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Закрыть", "Close"))
        self.run_button = buttons.addButton(tr("Посчитать", "Calculate"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.run_button.setObjectName("primary")
        self.run_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.items.currentRowChanged.connect(self._show_example)
        self.run_button.setEnabled(bool(examples))
        if examples:
            self.items.setCurrentRow(0)

    @staticmethod
    def _text(name=""):
        label = QLabel()
        label.setObjectName(name)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    @property
    def selected_example(self):
        row = self.items.currentRow()
        return self.examples[row] if row >= 0 else None

    def _show_example(self, row):
        self.run_button.setEnabled(row >= 0)
        if row < 0:
            return
        example = self.examples[row]
        self.title.setText(f"{row + 1}. {example.title}")
        self.description.setText(tr(*example.description))
        self.materials.setText("\n".join(f"• {tr(*material)}" for material in example.materials))
        diagram = QPixmap(str(example.directory / "diagram.svg"))
        if diagram.isNull():
            self.diagram.setText(tr("Схема недоступна.", "Diagram unavailable."))
        else:
            self.diagram.setPixmap(diagram.scaled(QSize(515, 225), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
