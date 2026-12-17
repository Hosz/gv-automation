"""Animated, hover-pausable, click-to-dismiss toast notification overlay."""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.ui.icons import make_icon
from app.ui.theme import get_tokens


class _ToastProgressBar(QWidget):
    """Crisp 2px bottom countdown strip showing remaining toast lifetime."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(2)
        self._ratio = 1.0
        self._color = QColor("#10B981")
        self._track = QColor(255, 255, 255, 22)

    def set_colors(self, accent_hex: str, is_light: bool) -> None:
        self._color = QColor(accent_hex)
        self._track = QColor(0, 0, 0, 18) if is_light else QColor(255, 255, 255, 22)
        self.update()

    def set_ratio(self, ratio: float) -> None:
        self._ratio = max(0.0, min(1.0, ratio))
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._track)
        fill_w = int(round(self.width() * self._ratio))
        if fill_w > 0:
            painter.fillRect(0, 0, fill_w, self.height(), self._color)
        painter.end()


class ToastBanner(QFrame):
    """Floating bottom-right toast banner with slide/fade choreography, icon, and countdown bar."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = "dark"
        self._kind = "ok"
        self._closing = False
        self._hovered = False
        self._bottom_clearance = 72

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to dismiss (hover to pause)")
        self.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QWidget(self)
        body.setStyleSheet("background: transparent; border: none;")
        row = QHBoxLayout(body)
        row.setContentsMargins(12, 9, 10, 8)
        row.setSpacing(8)

        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(16, 16)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setStyleSheet("background: transparent; border: none;")

        self._text_lbl = QLabel("")
        self._text_lbl.setStyleSheet("background: transparent; border: none;")
        self._text_lbl.setMaximumWidth(460)
        self._text_lbl.setWordWrap(False)

        self._close_lbl = QLabel()
        self._close_lbl.setFixedSize(14, 14)
        self._close_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._close_lbl.setStyleSheet("background: transparent; border: none;")

        row.addWidget(self._icon_lbl)
        row.addWidget(self._text_lbl, 1)
        row.addWidget(self._close_lbl)
        outer.addWidget(body)

        self._progress = _ToastProgressBar(self)
        outer.addWidget(self._progress)

        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity)

        self._enter_group = QParallelAnimationGroup(self)
        self._enter_pos = QPropertyAnimation(self, b"pos", self)
        self._enter_pos.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._enter_op = QPropertyAnimation(self._opacity, b"opacity", self)
        self._enter_op.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._enter_group.addAnimation(self._enter_pos)
        self._enter_group.addAnimation(self._enter_op)

        self._exit_group = QParallelAnimationGroup(self)
        self._exit_pos = QPropertyAnimation(self, b"pos", self)
        self._exit_pos.setEasingCurve(QEasingCurve.Type.InQuad)
        self._exit_op = QPropertyAnimation(self._opacity, b"opacity", self)
        self._exit_op.setEasingCurve(QEasingCurve.Type.InQuad)
        self._exit_group.addAnimation(self._exit_pos)
        self._exit_group.addAnimation(self._exit_op)
        self._exit_group.finished.connect(self._on_exit_finished)

        self._life_anim = QVariantAnimation(self)
        self._life_anim.setStartValue(1.0)
        self._life_anim.setEndValue(0.0)
        self._life_anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._life_anim.valueChanged.connect(self._on_life_tick)
        self._life_anim.finished.connect(self._start_exit)

        if parent is not None:
            parent.installEventFilter(self)

    def set_theme(self, mode: str) -> None:
        self._theme = mode
        if self.isVisible():
            self._apply_visual_style(self._kind)

    def set_bottom_clearance(self, px: int) -> None:
        self._bottom_clearance = max(24, int(px))
        if self.isVisible() and not self._closing:
            if self._enter_group.state() != QParallelAnimationGroup.State.Running:
                self.move(self._target_pos())

    def _apply_visual_style(self, kind: str) -> None:
        t = get_tokens(self._theme)
        is_light = self._theme == "light"
        if kind == "error":
            bg, border, stripe, fg, icon_name = (
                t["toast_err_bg"],
                t["crimson_border"],
                t["crimson"],
                t["toast_err_fg"],
                "alert",
            )
        elif kind == "warn":
            bg, border, stripe, fg, icon_name = (
                t["toast_warn_bg"],
                t["amber_border"],
                t["amber"],
                t["toast_warn_fg"],
                "alert",
            )
        elif kind == "info":
            bg, border, stripe, fg, icon_name = (
                t["info_bg"],
                t["sky_border"],
                t["sky"],
                t["ink"],
                "info",
            )
        else:
            bg, border, stripe, fg, icon_name = (
                t["toast_ok_bg"],
                t["accent_border"],
                t["accent"],
                t["toast_ok_fg"],
                "check",
            )

        self.setStyleSheet(
            f"ToastBanner {{ background-color: {bg}; border: 1px solid {border}; "
            f"border-left: 3px solid {stripe}; border-radius: 7px; }}"
        )
        self._text_lbl.setStyleSheet(
            f"color: {fg}; font-weight: 600; font-size: 12px; background: transparent; border: none;"
        )
        self._icon_lbl.setPixmap(make_icon(icon_name, stripe, 15).pixmap(15, 15))
        self._close_lbl.setPixmap(make_icon("x", t["muted"], 11).pixmap(11, 11))
        self._progress.set_colors(stripe, is_light)

    def _target_pos(self) -> QPoint:
        p = self.parentWidget()
        if p is None or not shiboken6.isValid(p):
            return QPoint(16, 16)
        x = max(16, p.width() - self.width() - 22)
        y = max(16, p.height() - self.height() - self._bottom_clearance)
        return QPoint(x, y)

    def show_message(self, text: str, kind: str = "ok", duration_ms: int = 2600) -> None:
        if not shiboken6.isValid(self):
            return
        self._kind = kind
        self._closing = False
        was_visible = self.isVisible() and self._opacity.opacity() > 0.4

        self._enter_group.stop()
        self._exit_group.stop()
        self._life_anim.stop()

        self._apply_visual_style(kind)
        self._text_lbl.setText(text)
        self.adjustSize()

        target = self._target_pos()
        start_offset = 6 if was_visible else 14
        start_pos = QPoint(target.x(), target.y() + start_offset)

        self.move(start_pos)
        self.raise_()
        self.show()

        self._enter_pos.setDuration(130 if was_visible else 175)
        self._enter_pos.setStartValue(start_pos)
        self._enter_pos.setEndValue(target)

        self._enter_op.setDuration(120 if was_visible else 165)
        self._enter_op.setStartValue(0.75 if was_visible else 0.0)
        self._enter_op.setEndValue(1.0)
        self._enter_group.start()

        self._progress.set_ratio(1.0)
        self._life_anim.setDuration(max(600, duration_ms))
        self._life_anim.start()
        if self._hovered:
            self._life_anim.pause()

    def _on_life_tick(self, value: object) -> None:
        if shiboken6.isValid(self._progress):
            self._progress.set_ratio(float(value))

    def _start_exit(self) -> None:
        if not shiboken6.isValid(self) or not self.isVisible() or self._closing:
            return
        self._closing = True
        self._enter_group.stop()
        self._life_anim.stop()

        cur = self.pos()
        end = QPoint(cur.x(), cur.y() + 10)
        self._exit_pos.setDuration(175)
        self._exit_pos.setStartValue(cur)
        self._exit_pos.setEndValue(end)
        self._exit_op.setDuration(175)
        self._exit_op.setStartValue(self._opacity.opacity())
        self._exit_op.setEndValue(0.0)
        self._exit_group.start()

    def _on_exit_finished(self) -> None:
        if shiboken6.isValid(self) and self._closing:
            self._closing = False
            self.hide()

    def dismiss(self) -> None:
        self._hovered = False
        self._start_exit()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        if self._life_anim.state() == QVariantAnimation.State.Running:
            self._life_anim.pause()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        if self._life_anim.state() == QVariantAnimation.State.Paused:
            self._life_anim.resume()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.dismiss()
        super().mousePressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            if self.isVisible() and not self._closing:
                target = self._target_pos()
                if self._enter_group.state() != QParallelAnimationGroup.State.Running:
                    self.move(target)
        return super().eventFilter(watched, event)
