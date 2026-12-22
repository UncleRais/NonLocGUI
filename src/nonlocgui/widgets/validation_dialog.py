"""Display the validation report for the current project."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QScrollArea, QVBoxLayout, QWidget,
)

from nonlocgui.i18n import tr


class ValidationDialog(QDialog):
    def __init__(self, checks, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("Проверка постановки", "Project validation"))
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        contents = QWidget()
        items = QGridLayout(contents)
        items.setContentsMargins(0, 0, 0, 0)
        items.setSpacing(8)
        items.setColumnStretch(1, 1)
        items.setAlignment(Qt.AlignmentFlag.AlignTop)
        for index, check in enumerate(checks):
            error = check.status == "error"
            badge = self._label("✕" if error else "✓", "validationStatus")
            badge.setProperty("status", "error" if error else "configured")
            items.addWidget(badge, index, 0, Qt.AlignmentFlag.AlignTop)
            title = check.title
            if not error and check.has_defaults:
                title += tr(" (по умолчанию)", " (default)")
            row = QVBoxLayout()
            row.setSpacing(3)
            row.addWidget(self._label(title, "validationHeading"))
            if error:
                row.addWidget(self._label("\n".join(check.errors), "validationError"))
            items.addLayout(row, index, 1)

        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(contents)
        width = 430
        scroll.setFixedSize(width, min(items.heightForWidth(width), 300))
        layout.addWidget(scroll)

        footer = QHBoxLayout()
        if all(check.status != "error" for check in checks):
            footer.addWidget(self._label(tr("Постановка готова к расчету", "The project is ready to solve"),
                                         "validationReady"), 1)
        else:
            footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Закрыть", "Close"))
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)

    @staticmethod
    def _label(text, name=""):
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label
