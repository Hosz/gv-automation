"""Dynamic placeholder variable bar with live fill indicators and tactile field states."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.motion import pulse_widget
from app.ui.theme import get_tokens


class VariableBar(QFrame):
    """Shows compact labeled inputs for every `[Placeholder]` extracted from the active scenario."""

    valuesChanged = Signal(dict)

    CORE_KEYS = ["Player ID", "Round ID", "Game"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("panel", True)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._theme = "dark"
        self._inputs: dict[str, QLineEdit] = {}
        self._required_keys: set[str] = set()
        self._current_names: list[str] = []
        self._cols = 3
        self._was_all_filled = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        header = QLabel("TEMPLATE VARIABLES & REFERENCES")
        header.setProperty("role", "sectionLabel")
        hdr.addWidget(header)
        hdr.addStretch()

        self._status_pill = QLabel("Optional refs")
        self._status_pill.setProperty("mono", True)
        hdr.addWidget(self._status_pill)
        outer.addLayout(hdr)

        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(6)
        outer.addLayout(self._grid)

        self.set_placeholders([], preserve_values=False)

    def set_theme(self, mode: str) -> None:
        self._theme = mode
        self._update_field_states(animate_completion=False)

    def set_placeholders(self, names: list[str], preserve_values: bool = True) -> None:
        old = self.get_values() if preserve_values else {}
        self._current_names = list(names)

        # Placeholders explicitly extracted from the active scenario template
        filtered_names = [n for n in names if "screenshot" not in n.lower()]
        self._required_keys = set(filtered_names)

        # Always include core references + any extra placeholders from the template
        merged: list[str] = []
        for key in list(self.CORE_KEYS) + filtered_names:
            if key not in merged:
                merged.append(key)

        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._inputs.clear()

        cols = self._cols
        for col in range(3):
            self._grid.setColumnStretch(col, 1 if col < cols else 0)

        for idx, name in enumerate(merged):
            r = (idx // cols) * 2
            c = idx % cols

            is_req = name in self._required_keys
            short_label = name if len(name) <= 32 else f"{name[:29].rstrip()}..."
            lbl = QLabel(f"{short_label.upper()} *" if is_req else short_label.upper())
            lbl.setToolTip(name)
            lbl.setProperty("role", "fieldLabel")
            lbl.setMinimumWidth(0)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

            edit = QLineEdit()
            edit.setMinimumWidth(0)
            edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            edit.setClearButtonEnabled(True)
            edit.setPlaceholderText(f"[{name}]" if is_req else f"[{name}] (optional)")
            if any(tok in name.lower() for tok in ("id", "time", "amount", "utc")):
                edit.setProperty("mono", True)
            if name in old:
                edit.setText(old[name])
            edit.textChanged.connect(self._on_any_change)

            self._grid.addWidget(lbl, r, c)
            self._grid.addWidget(edit, r + 1, c)
            self._inputs[name] = edit

        self._was_all_filled = False
        self._update_field_states(animate_completion=False)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        w = self.width()
        target_cols = 3 if w >= 520 else (2 if w >= 320 else 1)
        if target_cols != self._cols:
            self._cols = target_cols
            self.set_placeholders(self._current_names, preserve_values=True)

    def get_values(self) -> dict[str, str]:
        return {k: inp.text().strip() for k, inp in self._inputs.items()}

    def set_value(self, key: str, value: str, emit: bool = True) -> None:
        if key in self._inputs:
            self._inputs[key].blockSignals(True)
            self._inputs[key].setText(value)
            self._inputs[key].blockSignals(False)
            self._update_field_states(animate_completion=False)
            if emit:
                self._on_any_change()

    def clear_values(self) -> None:
        for inp in self._inputs.values():
            inp.blockSignals(True)
            inp.clear()
            inp.blockSignals(False)
        self._was_all_filled = False
        self._update_field_states(animate_completion=False)

    def _update_field_states(self, *, animate_completion: bool) -> None:
        t = get_tokens(self._theme)
        filled_req = 0
        total_req = len(self._required_keys)
        total_filled = 0

        for name, inp in self._inputs.items():
            val = inp.text().strip()
            is_req = name in self._required_keys
            if val:
                state = "filled"
                total_filled += 1
                if is_req:
                    filled_req += 1
            elif is_req:
                state = "missing"
            else:
                state = "neutral"

            if inp.property("varState") != state:
                inp.setProperty("varState", state)
                inp.style().unpolish(inp)
                inp.style().polish(inp)

        if total_req > 0:
            all_filled = filled_req == total_req
            if all_filled:
                self._status_pill.setText(f"{filled_req}/{total_req} filled")
                self._status_pill.setStyleSheet(
                    f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                    f"border: 1px solid {t['accent_border']}; border-radius: 4px; "
                    "padding: 1px 7px; font-size: 10.5px; font-weight: 600;"
                )
                if animate_completion and not self._was_all_filled:
                    pulse_widget(self._status_pill, "ok", self._theme, duration_ms=420, radius=4.0)
            else:
                self._status_pill.setText(f"{filled_req}/{total_req} required")
                self._status_pill.setStyleSheet(
                    f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                    f"border: 1px solid {t['amber_border']}; border-radius: 4px; "
                    "padding: 1px 7px; font-size: 10.5px; font-weight: 600;"
                )
            self._was_all_filled = all_filled
        else:
            if total_filled > 0:
                self._status_pill.setText(f"{total_filled} ref(s) set")
                self._status_pill.setStyleSheet(
                    f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                    f"border: 1px solid {t['accent_border']}; border-radius: 4px; "
                    "padding: 1px 7px; font-size: 10.5px; font-weight: 600;"
                )
            else:
                self._status_pill.setText("Optional refs")
                self._status_pill.setStyleSheet(
                    f"background-color: {t['control']}; color: {t['muted']}; "
                    f"border: 1px solid {t['border']}; border-radius: 4px; "
                    "padding: 1px 7px; font-size: 10.5px;"
                )
            self._was_all_filled = False

    def _on_any_change(self) -> None:
        self._update_field_states(animate_completion=True)
        self.valuesChanged.emit(self.get_values())
