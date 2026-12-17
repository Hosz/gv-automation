"""Inline QA Guardrail alert banner with tactile severity transitions and attention cues."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.services.guardrails import GuardrailAlert
from app.ui.icons import make_icon
from app.ui.motion import pulse_widget, shake_widget
from app.ui.theme import get_tokens

_SEV_RANK = {"ok": 0, "warning": 1, "error": 2}


class GuardrailBanner(QFrame):
    """Displays real-time QA guardrail status (OK / Warning / Critical Error) with live feedback."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = "dark"
        self._alerts: list[GuardrailAlert] = []
        self._current_level = ""
        self._last_codes: tuple[str, ...] = ()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 7, 10, 7)
        self._layout.setSpacing(4)

    def set_theme(self, mode: str) -> None:
        self._theme = mode
        self._render(pulse_on_change=False)

    def has_errors(self) -> bool:
        return any(a.level == "error" for a in self._alerts)

    def has_warnings(self) -> bool:
        return any(a.level == "warning" for a in self._alerts)

    def pulse_attention(self) -> None:
        """Tactile nudge called when user attempts an action while critical QA errors exist."""
        if not self.isVisible():
            return
        kind = "error" if self.has_errors() else ("warn" if self.has_warnings() else "ok")
        shake_widget(self, amplitude=4.5, duration_ms=260)
        pulse_widget(self, kind=kind, theme=self._theme, duration_ms=480, radius=6.0)

    def set_alerts(self, alerts: list[GuardrailAlert]) -> None:
        self._alerts = alerts
        self._render(pulse_on_change=True)

    def _render(self, *, pulse_on_change: bool) -> None:
        alerts = self._alerts
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not alerts:
            self._current_level = ""
            self._last_codes = ()
            self.hide()
            return
        self.show()

        t = get_tokens(self._theme)
        levels = {a.level for a in alerts}
        if "error" in levels:
            new_level = "error"
            stripe, bg, border, fg = (
                t["crimson"],
                t["crimson_bg"],
                t["crimson_border"],
                t["crimson"],
            )
        elif "warning" in levels:
            new_level = "warning"
            stripe, bg, border, fg = (
                t["amber"],
                t["amber_bg"],
                t["amber_border"],
                t["amber"],
            )
        else:
            new_level = "ok"
            stripe, bg, border, fg = (
                t["accent"],
                t["accent_tint"],
                t["accent_border"],
                t["accent"],
            )

        self.setStyleSheet(
            f"GuardrailBanner {{ background-color: {bg}; border: 1px solid {border}; "
            f"border-left: 3px solid {stripe}; border-radius: 6px; }}"
        )

        ordered = sorted(
            alerts, key=lambda a: {"error": 0, "warning": 1, "ok": 2}.get(a.level, 3)
        )
        visible_alerts = ordered[:3]
        overflow = max(0, len(ordered) - len(visible_alerts))

        for idx, alert in enumerate(visible_alerts):
            row_w = QWidget()
            row_w.setStyleSheet("background: transparent; border: none;")
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 0, 0, 0)
            row_l.setSpacing(7)

            if alert.level == "error":
                ic_color, ic_name = t["crimson"], "alert"
            elif alert.level == "warning":
                ic_color, ic_name = t["amber"], "alert"
            else:
                ic_color, ic_name = t["accent"], "check"

            ic_lbl = QLabel()
            ic_lbl.setPixmap(make_icon(ic_name, ic_color, 14).pixmap(14, 14))
            ic_lbl.setFixedSize(16, 16)
            ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            txt = QLabel(alert.message)
            txt.setWordWrap(True)
            txt.setStyleSheet(
                f"color: {fg}; font-size: 12px; font-weight: 500; background: transparent;"
            )

            row_l.addWidget(ic_lbl)
            row_l.addWidget(txt, 1)

            if idx == 0 and overflow > 0:
                more_lbl = QLabel(f"+{overflow} more")
                more_lbl.setProperty("mono", True)
                more_lbl.setStyleSheet(
                    f"color: {fg}; background-color: transparent; "
                    f"border: 1px solid {border}; border-radius: 4px; "
                    "padding: 1px 6px; font-size: 10.5px; font-weight: 600;"
                )
                row_l.addWidget(more_lbl, 0, Qt.AlignmentFlag.AlignTop)

            self._layout.addWidget(row_w)

        new_codes = tuple(a.code for a in ordered)
        prev_level = self._current_level
        self._current_level = new_level
        self._last_codes = new_codes

        if pulse_on_change and prev_level and self.isVisible():
            prev_rank = _SEV_RANK.get(prev_level, 0)
            new_rank = _SEV_RANK.get(new_level, 0)
            if new_rank > prev_rank:
                # Severity escalated -> immediate tactile highlight
                pulse_widget(
                    self,
                    kind="error" if new_level == "error" else "warn",
                    theme=self._theme,
                    duration_ms=420,
                    radius=6.0,
                )
            elif new_level == "ok" and prev_rank > 0:
                # Transitioned to ALL CLEAR -> crisp green settle pulse
                pulse_widget(
                    self,
                    kind="ok",
                    theme=self._theme,
                    duration_ms=460,
                    radius=6.0,
                )
