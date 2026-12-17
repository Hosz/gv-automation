"""Tactile microinteractions, physical press feedback, and lightweight Qt animations."""

from __future__ import annotations

import math

import shiboken6
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGraphicsOpacityEffect,
    QPushButton,
    QTabBar,
    QWidget,
)

from app.ui.icons import make_icon
from app.ui.theme import get_tokens

_QWIDGETSIZE_MAX = 16777215


def _repolish(widget: QWidget) -> None:
    if not shiboken6.isValid(widget):
        return
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class _RippleOverlay(QWidget):
    """Restrained capacitive click-point pulse clipped cleanly inside a QPushButton."""

    def __init__(
        self,
        parent: QPushButton,
        origin: QPointF,
        color: QColor,
        radius: float = 6.0,
        duration_ms: int = 220,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._origin = origin
        self._color = QColor(color)
        self._corner_radius = radius
        self._progress = 0.0

        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(duration_ms)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)
        self._anim.finished.connect(self._cleanup)
        self._anim.start()

    def _on_tick(self, value: object) -> None:
        if not shiboken6.isValid(self):
            return
        parent = self.parentWidget()
        if parent is not None and shiboken6.isValid(parent):
            if self.geometry() != parent.rect():
                self.setGeometry(parent.rect())
        self._progress = float(value)
        self.update()

    def _cleanup(self) -> None:
        if shiboken6.isValid(self):
            self.hide()
            self.deleteLater()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if self._progress >= 1.0:
            return
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        clip_path = QPainterPath()
        clip_path.addRoundedRect(
            QRectF(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0)),
            self._corner_radius,
            self._corner_radius,
        )
        painter.setClipPath(clip_path)

        max_dist = math.hypot(
            max(self._origin.x(), w - self._origin.x()),
            max(self._origin.y(), h - self._origin.y()),
        )
        cur_radius = max(4.0, max_dist * (0.18 + 0.92 * self._progress))
        alpha_factor = (1.0 - self._progress) ** 1.35

        fill = QColor(self._color)
        fill.setAlphaF(min(1.0, max(0.0, self._color.alphaF() * alpha_factor)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(self._origin, cur_radius, cur_radius)

        # Subtle inner flash ring on initial contact
        if self._progress < 0.65:
            ring_alpha = (1.0 - self._progress / 0.65) * 0.28
            ring_color = QColor(self._color)
            ring_color.setAlphaF(min(1.0, max(0.0, ring_alpha)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ring_color, 1.25))
            painter.drawRoundedRect(
                QRectF(1.0, 1.0, max(1.0, w - 2.0), max(1.0, h - 2.0)),
                max(1.0, self._corner_radius - 0.5),
                max(1.0, self._corner_radius - 0.5),
            )
        painter.end()


def _ripple_color_for_button(btn: QPushButton) -> tuple[QColor, float]:
    variant = str(btn.property("variant") or "")
    feedback = str(btn.property("feedback") or "")
    is_chip = bool(btn.property("chip"))
    is_nav = bool(btn.property("navItem"))

    radius = 5.0 if is_chip else 6.0
    if feedback == "ok" or variant == "primary":
        c = QColor("#FFFFFF")
        c.setAlphaF(0.28)
        return c, radius
    if feedback == "warn" or variant == "amber":
        c = QColor("#E5A93C")
        c.setAlphaF(0.26)
        return c, radius
    if variant == "danger":
        c = QColor("#E05A5A")
        c.setAlphaF(0.24)
        return c, radius
    if is_nav or is_chip or btn.isChecked():
        c = QColor("#10B981")
        c.setAlphaF(0.22)
        return c, radius
    c = QColor("#10B981")
    c.setAlphaF(0.17)
    return c, radius


def trigger_button_pulse(btn: QPushButton, pos: QPoint | QPointF | None = None) -> None:
    """Fire a crisp, clipped tactile press pulse inside a QPushButton."""
    if not shiboken6.isValid(btn) or not btn.isVisible() or not btn.isEnabled():
        return
    if btn.width() < 8 or btn.height() < 8:
        return

    origin = (
        QPointF(pos)
        if pos is not None
        else QPointF(btn.width() * 0.5, btn.height() * 0.5)
    )
    color, radius = _ripple_color_for_button(btn)
    _RippleOverlay(btn, origin, color, radius=radius, duration_ms=215)


class _FieldFlashOverlay(QWidget):
    """Non-destructive inner highlight flash signaling programmatic updates or confirmations."""

    def __init__(
        self,
        parent: QWidget,
        color_hex: str,
        radius: float = 6.0,
        duration_ms: int = 420,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("_FieldFlashOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._color = QColor(color_hex)
        self._radius = radius
        self._strength = 1.0

        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setDuration(duration_ms)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)
        self._anim.finished.connect(self._cleanup)
        self._anim.start()

    def restart(self, color_hex: str, radius: float, duration_ms: int) -> None:
        self._color = QColor(color_hex)
        self._radius = radius
        self._strength = 1.0
        self._anim.stop()
        self._anim.setDuration(duration_ms)
        parent = self.parentWidget()
        if parent is not None and shiboken6.isValid(parent):
            self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self._anim.start()

    def _on_tick(self, value: object) -> None:
        if not shiboken6.isValid(self):
            return
        parent = self.parentWidget()
        if parent is not None and shiboken6.isValid(parent):
            if self.geometry() != parent.rect():
                self.setGeometry(parent.rect())
        self._strength = float(value)
        self.update()

    def _cleanup(self) -> None:
        if shiboken6.isValid(self):
            self.hide()
            self.deleteLater()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if self._strength <= 0.01:
            return
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        fill = QColor(self._color)
        fill.setAlphaF(0.16 * self._strength)
        border = QColor(self._color)
        border.setAlphaF(0.78 * self._strength)

        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.5))
        painter.drawRoundedRect(
            QRectF(0.75, 0.75, max(1.0, w - 1.5), max(1.0, h - 1.5)),
            self._radius,
            self._radius,
        )
        painter.end()


def pulse_widget(
    widget: QWidget,
    kind: str = "ok",
    theme: str = "dark",
    duration_ms: int = 420,
    radius: float = 6.0,
) -> None:
    """Flash a subtle inner border/surface highlight on a widget without modifying its stylesheet."""
    if not shiboken6.isValid(widget) or not widget.isVisible():
        return
    if widget.width() < 6 or widget.height() < 6:
        return

    t = get_tokens(theme)
    color_map = {
        "ok": t["accent"],
        "accent": t["accent"],
        "warn": t["amber"],
        "amber": t["amber"],
        "error": t["crimson"],
        "crimson": t["crimson"],
        "info": t["sky"],
        "sky": t["sky"],
    }
    color_hex = color_map.get(kind, t["accent"])

    existing = widget.findChild(_FieldFlashOverlay, "_FieldFlashOverlay")
    if existing is not None and shiboken6.isValid(existing):
        existing.restart(color_hex, radius, duration_ms)
    else:
        _FieldFlashOverlay(widget, color_hex, radius=radius, duration_ms=duration_ms)


class _ButtonConfirmController(QObject):
    """Per-button controller that manages inline confirmation state safely across re-clicks."""

    def __init__(self, btn: QPushButton) -> None:
        super().__init__(btn)
        self.setObjectName("_ButtonConfirmController")
        self._btn = btn
        self._active = False
        self._orig_text = btn.text()
        self._orig_icon = QIcon(btn.icon())
        self._orig_feedback = btn.property("feedback")

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.restore)

    def update_base_text(self, text: str) -> None:
        self._orig_text = text
        if not self._active and shiboken6.isValid(self._btn):
            self._btn.setText(text)

    def update_base_icon(self, icon: QIcon) -> None:
        self._orig_icon = QIcon(icon)
        if not self._active and shiboken6.isValid(self._btn):
            self._btn.setIcon(icon)

    def flash(
        self,
        confirm_text: str,
        *,
        kind: str = "ok",
        duration_ms: int = 1250,
        theme: str = "dark",
    ) -> None:
        if not shiboken6.isValid(self._btn):
            return
        if not self._active:
            self._orig_text = self._btn.text()
            self._orig_icon = QIcon(self._btn.icon())
            self._orig_feedback = self._btn.property("feedback")
            self._active = True

        t = get_tokens(theme)
        variant = str(self._btn.property("variant") or "")
        if kind == "warn":
            icon_color = t["amber"]
            icon_name = "alert"
        elif variant == "primary":
            icon_color = t["accent_ink"]
            icon_name = "check_plain"
        else:
            icon_color = t["accent"]
            icon_name = "check_plain"

        self._btn.setProperty("feedback", kind)
        if not self._orig_icon.isNull() or self._btn.width() >= 76:
            self._btn.setIcon(make_icon(icon_name, icon_color, 14))
        self._btn.setText(confirm_text)
        _repolish(self._btn)
        trigger_button_pulse(self._btn)
        self._timer.start(duration_ms)

    def restore(self) -> None:
        self._timer.stop()
        if not self._active:
            return
        self._active = False
        if not shiboken6.isValid(self._btn):
            return
        self._btn.setText(self._orig_text)
        self._btn.setIcon(self._orig_icon)
        self._btn.setProperty("feedback", self._orig_feedback or "")
        _repolish(self._btn)


def _get_confirm_controller(btn: QPushButton) -> _ButtonConfirmController:
    ctrl = btn.findChild(_ButtonConfirmController, "_ButtonConfirmController")
    if ctrl is None or not shiboken6.isValid(ctrl):
        ctrl = _ButtonConfirmController(btn)
    return ctrl


def flash_button_confirm(
    btn: QPushButton,
    confirm_text: str,
    *,
    kind: str = "ok",
    duration_ms: int = 1250,
    theme: str = "dark",
) -> None:
    """Temporarily transform a button into a crisp inline confirmation state, then revert cleanly."""
    if not shiboken6.isValid(btn):
        return
    _get_confirm_controller(btn).flash(
        confirm_text, kind=kind, duration_ms=duration_ms, theme=theme
    )


def set_button_base_text(btn: QPushButton, text: str) -> None:
    """Update a button's resting text safely even while an inline confirmation flash is active."""
    if not shiboken6.isValid(btn):
        return
    ctrl = btn.findChild(_ButtonConfirmController, "_ButtonConfirmController")
    if ctrl is not None and shiboken6.isValid(ctrl):
        ctrl.update_base_text(text)
    else:
        btn.setText(text)


def set_button_base_icon(btn: QPushButton, icon: QIcon) -> None:
    """Update a button's resting icon safely even while an inline confirmation flash is active."""
    if not shiboken6.isValid(btn):
        return
    ctrl = btn.findChild(_ButtonConfirmController, "_ButtonConfirmController")
    if ctrl is not None and shiboken6.isValid(ctrl):
        ctrl.update_base_icon(icon)
    else:
        btn.setIcon(icon)


class _ShakeController(QObject):
    """Per-widget damped horizontal shake controller that never drifts widget geometry."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.setObjectName("_ShakeController")
        self._widget = widget
        self._base_pos: QPoint | None = None
        self._amplitude = 5.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_tick)
        self._anim.finished.connect(self._on_finished)

    def start(self, amplitude: float = 5.0, duration_ms: int = 260) -> None:
        if not shiboken6.isValid(self._widget) or not self._widget.isVisible():
            return
        if self._anim.state() != QVariantAnimation.State.Running:
            self._base_pos = QPoint(self._widget.pos())
        else:
            self._anim.stop()
            if self._base_pos is not None:
                self._widget.move(self._base_pos)
        self._amplitude = amplitude
        self._anim.setDuration(duration_ms)
        self._anim.start()

    def _on_tick(self, value: object) -> None:
        if not shiboken6.isValid(self._widget) or self._base_pos is None:
            return
        t = float(value)
        offset = int(round(math.sin(t * math.pi * 3.5) * (1.0 - t) * self._amplitude))
        self._widget.move(self._base_pos.x() + offset, self._base_pos.y())

    def _on_finished(self) -> None:
        if shiboken6.isValid(self._widget) and self._base_pos is not None:
            self._widget.move(self._base_pos)
        self._base_pos = None


def shake_widget(widget: QWidget, amplitude: float = 5.0, duration_ms: int = 260) -> None:
    """Play a gentle, non-blocking tactile horizontal nudge on a widget."""
    if not shiboken6.isValid(widget) or not widget.isVisible():
        return
    ctrl = widget.findChild(_ShakeController, "_ShakeController")
    if ctrl is None or not shiboken6.isValid(ctrl):
        ctrl = _ShakeController(widget)
    ctrl.start(amplitude=amplitude, duration_ms=duration_ms)


class _CollapsibleController(QObject):
    """Smooth maximumHeight reveal/collapse controller for accordions and conditional panels."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.setObjectName("_CollapsibleController")
        self._widget = widget
        self._target_show = widget.isVisible()
        self._anim = QPropertyAnimation(widget, b"maximumHeight", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_finished)

    def set_expanded(self, show: bool, duration_ms: int = 165, animate: bool = True) -> None:
        if not shiboken6.isValid(self._widget):
            return
        parent = self._widget.parentWidget()
        can_animate = (
            animate
            and parent is not None
            and shiboken6.isValid(parent)
            and parent.isVisible()
        )
        if not can_animate:
            self._anim.stop()
            self._target_show = show
            self._widget.setMaximumHeight(_QWIDGETSIZE_MAX)
            self._widget.setVisible(show)
            return

        if show == self._target_show and self._anim.state() == QPropertyAnimation.State.Running:
            return
        if show and self._widget.isVisible() and self._anim.state() != QPropertyAnimation.State.Running:
            self._widget.setMaximumHeight(_QWIDGETSIZE_MAX)
            return
        if not show and not self._widget.isVisible():
            return

        self._anim.stop()
        self._target_show = show
        self._anim.setDuration(duration_ms)

        if show:
            self._widget.setMaximumHeight(_QWIDGETSIZE_MAX)
            self._widget.show()
            target_h = max(32, self._widget.sizeHint().height())
            self._widget.setMaximumHeight(0)
            self._anim.setStartValue(0)
            self._anim.setEndValue(target_h)
            self._anim.start()
        else:
            start_h = max(self._widget.height(), self._widget.sizeHint().height())
            self._widget.setMaximumHeight(start_h)
            self._anim.setStartValue(start_h)
            self._anim.setEndValue(0)
            self._anim.start()

    def _on_finished(self) -> None:
        if not shiboken6.isValid(self._widget):
            return
        if self._target_show:
            self._widget.setMaximumHeight(_QWIDGETSIZE_MAX)
        else:
            self._widget.hide()
            self._widget.setMaximumHeight(_QWIDGETSIZE_MAX)


def animate_collapsible(
    widget: QWidget, show: bool, *, duration_ms: int = 165, animate: bool = True
) -> None:
    """Smoothly expand or collapse a panel/section while keeping layout elasticity intact."""
    if not shiboken6.isValid(widget):
        return
    ctrl = widget.findChild(_CollapsibleController, "_CollapsibleController")
    if ctrl is None or not shiboken6.isValid(ctrl):
        ctrl = _CollapsibleController(widget)
    ctrl.set_expanded(show, duration_ms=duration_ms, animate=animate)


class _FadeInController(QObject):
    """Snappy view-transition opacity fade that removes its effect on finish for crisp HiDPI text."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.setObjectName("_FadeInController")
        self._widget = widget
        self._anim: QPropertyAnimation | None = None

    def play(self, duration_ms: int = 130, start_opacity: float = 0.62) -> None:
        if not shiboken6.isValid(self._widget) or not self._widget.isVisible():
            return
        if self._anim is not None and shiboken6.isValid(self._anim):
            self._anim.stop()

        effect = self._widget.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(self._widget)
            self._widget.setGraphicsEffect(effect)
        effect.setOpacity(start_opacity)

        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setStartValue(start_opacity)
        anim.setEndValue(1.0)
        anim.setDuration(duration_ms)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(self._cleanup)
        self._anim = anim
        anim.start()

    def _cleanup(self) -> None:
        if shiboken6.isValid(self._widget):
            if isinstance(self._widget.graphicsEffect(), QGraphicsOpacityEffect):
                self._widget.setGraphicsEffect(None)


def animate_fade_in(widget: QWidget, duration_ms: int = 130, start_opacity: float = 0.62) -> None:
    """Run a crisp, restrained fade-in transition and immediately detach the opacity effect."""
    if not shiboken6.isValid(widget) or not widget.isVisible():
        return
    ctrl = widget.findChild(_FadeInController, "_FadeInController")
    if ctrl is None or not shiboken6.isValid(ctrl):
        ctrl = _FadeInController(widget)
    ctrl.play(duration_ms=duration_ms, start_opacity=start_opacity)


class TactileAppFilter(QObject):
    """App-wide event filter adding universal pointing cursors and capacitive button press pulses."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("_TactileAppFilter")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()

        if etype in (QEvent.Type.HoverEnter, QEvent.Type.Enter, QEvent.Type.EnabledChange):
            if isinstance(watched, (QPushButton, QCheckBox, QComboBox, QTabBar)):
                if shiboken6.isValid(watched):
                    watched.setCursor(
                        Qt.CursorShape.PointingHandCursor
                        if watched.isEnabled()
                        else Qt.CursorShape.ArrowCursor
                    )
        elif etype == QEvent.Type.MouseButtonPress:
            if isinstance(watched, QPushButton) and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton and watched.isEnabled():
                    trigger_button_pulse(watched, event.position())
        elif etype == QEvent.Type.KeyPress:
            if isinstance(watched, QPushButton) and isinstance(event, QKeyEvent):
                if (
                    event.key()
                    in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and not event.isAutoRepeat()
                    and watched.isEnabled()
                ):
                    trigger_button_pulse(watched)

        return False


def install_tactile_feedback(app: QApplication | None = None) -> TactileAppFilter | None:
    """Install the global tactile event filter once on the active QApplication."""
    target = app or QApplication.instance()
    if target is None:
        return None
    existing = target.findChild(TactileAppFilter, "_TactileAppFilter")
    if existing is not None and shiboken6.isValid(existing):
        return existing
    flt = TactileAppFilter(target)
    target.installEventFilter(flt)
    return flt
