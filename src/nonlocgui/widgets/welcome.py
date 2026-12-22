"""An in-window welcome card that works with native Windows and Wayland windows."""

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QGraphicsBlurEffect, QGraphicsOpacityEffect, QGraphicsScene,
    QLabel, QPushButton, QVBoxLayout, QWidget,
)

from nonlocgui.i18n import tr


def _blurred_background(snapshot):
    if snapshot.isNull():
        return snapshot
    scene = QGraphicsScene()
    item = scene.addPixmap(snapshot)
    blur = QGraphicsBlurEffect()
    blur.setBlurRadius(16)
    blur.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(blur)
    result = QPixmap(snapshot.size())
    result.setDevicePixelRatio(snapshot.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    scene.render(painter, QRectF(QPointF(), result.deviceIndependentSize()), item.boundingRect())
    painter.end()
    return result


class WelcomeOverlay(QWidget):
    def __init__(self, window):
        background = _blurred_background(window.grab())
        super().__init__(window)
        self.setObjectName("welcomeOverlay")
        self.setAccessibleName(tr("NonLocGUI — численный расчёт нелокальных задач",
                                  "NonLocGUI — numerical simulation of nonlocal problems"))
        self._background = background
        self._previous_focus = QApplication.focusWidget()
        self._progress = 0.0
        self._closing = False
        self.card = QFrame(self)
        self.card.setObjectName("welcomeCard")
        self.card.setFixedWidth(460)
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(36, 30, 36, 30)
        layout.setSpacing(11)

        logo = QLabel()
        logo.setPixmap(window.windowIcon().pixmap(62, 62))
        title = QLabel("NonLocGUI")
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle = QLabel(tr("Численный расчёт нелокальных задач", "Numerical simulation of nonlocal problems"))
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        self.continue_button = QPushButton(tr("Продолжить", "Continue"))
        self.continue_button.setObjectName("primary")
        self.continue_button.setMinimumSize(156, 38)
        self.continue_button.setDefault(True)
        self.continue_button.clicked.connect(self.dismiss)
        layout.addWidget(logo, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(10)
        layout.addWidget(self.continue_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.card.adjustSize()
        self._opacity = QGraphicsOpacityEffect(self.card)
        self._opacity.setOpacity(0.0)
        self.card.setGraphicsEffect(self._opacity)

        self._animation = QVariantAnimation(self)
        self._animation.valueChanged.connect(self._set_progress)
        self._animation.finished.connect(self._finish)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.continue_button.setFocus(Qt.FocusReason.OtherFocusReason)
        QApplication.instance().installEventFilter(self)
        self._animate(1.0, 340, QEasingCurve.Type.OutCubic)

    def _animate(self, target, duration, curve):
        self._animation.stop()
        self._animation.setDuration(duration)
        self._animation.setEasingCurve(curve)
        self._animation.setStartValue(self._progress)
        self._animation.setEndValue(target)
        self._animation.start()

    def _set_progress(self, value):
        self._progress = value
        self._opacity.setOpacity(value)
        self._position_card()
        self.update()

    def _position_card(self):
        offset = round((1 - self._progress) * 20)
        self.card.move((self.width() - self.card.width()) // 2,
                       (self.height() - self.card.height()) // 2 + offset)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_card()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(self._progress)
        painter.drawPixmap(self.rect(), self._background)
        painter.fillRect(self.rect(), QColor(8, 13, 21, 105))

    def focusNextPrevChild(self, _next):
        return True

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.parentWidget() and kind == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        if self.isVisible():
            if kind == QEvent.Type.Shortcut:
                return True
            if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and isinstance(watched, QWidget):
                if watched.window() is self.window() and watched is not self and not self.isAncestorOf(watched):
                    return True
        return super().eventFilter(watched, event)

    def dismiss(self):
        if not self._closing:
            self._closing = True
            self._animate(0.0, 270, QEasingCurve.Type.InOutCubic)

    def _finish(self):
        if self._closing:
            QApplication.instance().removeEventFilter(self)
            self.hide()
            if self._previous_focus is not None:
                self._previous_focus.setFocus(Qt.FocusReason.OtherFocusReason)
            self.deleteLater()
