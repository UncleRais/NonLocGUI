"""Controls whose dropdowns stay inside their owner window."""

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QListView, QPushButton, QWidget

from nonlocgui.i18n import tr


def button(text, callback):
    control = QPushButton(text)
    control.clicked.connect(callback)
    return control


def default_text(value):
    return tr("По умолчанию ({value})", "Default ({value})", value=value)


class InWindowComboBox(QComboBox):
    """Use an ordinary child widget instead of a separate platform popup."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self._popup = None

    def set_default_item_text(self, label):
        if self.itemText(0) != label:
            self.setItemText(0, label)
        using_default = self.currentIndex() == 0
        if self.property("defaultValue") != using_default:
            self.setProperty("defaultValue", using_default)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def showPopup(self):
        if not self.count():
            return
        if self.property("defaultValue") is not None:
            self.setItemData(0, self.palette().color(QPalette.ColorRole.PlaceholderText), Qt.ItemDataRole.ForegroundRole)
        host = self.window()
        if self._popup is None:
            self._popup = QListView(host)
            self._popup.setObjectName("comboPopup")
            self._popup.setUniformItemSizes(True)
            self._popup.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
            self._popup.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._popup.setVerticalScrollMode(QListView.ScrollMode.ScrollPerItem)
            self._popup.setTextElideMode(Qt.TextElideMode.ElideRight)
            self._popup.clicked.connect(self._select_popup_item)
            self.destroyed.connect(self._popup.deleteLater)
        elif self._popup.parentWidget() is not host:
            self._popup.setParent(host)

        view = self._popup
        view.setModel(self.model())
        view.setRootIndex(self.rootModelIndex())
        view.setModelColumn(self.modelColumn())
        view.ensurePolished()
        width = min(host.width(), max(200, self.width(), view.sizeHintForColumn(self.modelColumn()) + 24))
        view.resize(width, host.height())
        view.doItemsLayout()
        chrome = view.height() - view.viewport().height()
        row_height = max(1, view.sizeHintForRow(0))
        desired_rows = min(self.count(), max(4, min(self.maxVisibleItems(), 14)))
        desired_height = desired_rows * row_height + chrome
        anchor = self.mapTo(host, QPoint())
        top = max(0, min(anchor.y(), host.height()))
        bottom = max(0, min(anchor.y() + self.height(), host.height()))
        below = host.height() - bottom
        above = top
        open_below = below >= desired_height or below >= above
        available = below if open_below else above
        if (available - chrome) // row_height < min(4, desired_rows):
            available = host.height()
        rows = min(desired_rows, (available - chrome) // row_height)
        if rows <= 0:
            return
        height = rows * row_height + chrome
        x = max(0, min(anchor.x(), host.width() - width))
        y = max(0, min(bottom if open_below else top - height, host.height() - height))
        view.setGeometry(x, y, width, height)
        index = self.model().index(self.currentIndex(), self.modelColumn(), self.rootModelIndex())
        view.setCurrentIndex(index)
        view.show()
        view.raise_()
        view.scrollTo(index, QListView.ScrollHint.EnsureVisible)
        view.setFocus(Qt.FocusReason.PopupFocusReason)
        QApplication.instance().installEventFilter(self)

    def hidePopup(self):
        if self._popup is not None:
            self._popup.hide()
            QApplication.instance().removeEventFilter(self)
        super().hidePopup()

    def hideEvent(self, event):
        self.hidePopup()
        super().hideEvent(event)

    def _select_popup_item(self, index):
        if not index.isValid() or not (index.flags() & Qt.ItemFlag.ItemIsEnabled):
            return
        row = index.row()
        self.hidePopup()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        self.setCurrentIndex(row)
        self.activated.emit(row)
        self.textActivated.emit(self.itemText(row))

    def eventFilter(self, watched, event):
        popup = self._popup
        if popup is None or not popup.isVisible():
            return super().eventFilter(watched, event)

        event_type = event.type()
        if event_type == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.hidePopup()
                self.setFocus(Qt.FocusReason.PopupFocusReason)
                if key != Qt.Key.Key_Escape:
                    self.focusNextPrevChild(key == Qt.Key.Key_Tab)
                return True
            if key in (Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Space):
                self._select_popup_item(popup.currentIndex())
                return True
        # The platform delivers pointer events to QWindow before forwarding them to a widget.
        elif isinstance(watched, QWidget) and event_type in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
            if watched is self and event_type == QEvent.Type.MouseButtonPress:
                self.hidePopup()
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                return True
            if watched is not popup and not popup.isAncestorOf(watched):
                self.hidePopup()
        elif event_type == QEvent.Type.ApplicationDeactivate or (
            watched is popup.parentWidget()
            and event_type in (QEvent.Type.Close, QEvent.Type.Hide, QEvent.Type.Resize, QEvent.Type.WindowDeactivate)
        ):
            self.hidePopup()
        return super().eventFilter(watched, event)
