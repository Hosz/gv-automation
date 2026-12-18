"""Modal dialog for AI-powered ticket field & scenario extraction from raw Teams messages."""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.db.models import AppSettings, Scenario
from app.services.ai.base import AIProvider, AIResponse
from app.services.ai.tasks import build_extract_ticket_request
from app.services.ai.worker import AIWorker, create_ai_provider
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens

_DISPLAY_FIELDS: list[tuple[str, str]] = [
    ("ticket_id", "Ticket ID"),
    ("operator_name", "Operator"),
    ("provider", "Provider"),
    ("player_id", "Player ID"),
    ("round_id", "Round ID"),
    ("game_name", "Game"),
    ("amount_eur", "Amount EUR"),
    ("money_involved", "Money / Balance"),
    ("operator_msg_time", "Op Msg Time"),
    ("issue_summary", "Issue Summary"),
    ("suggested_scenario_code", "Suggested Scenario"),
]


class AIExtractDialog(QDialog):
    """Paste a raw operator Teams message and extract structured fields via configured AI CLI."""

    def __init__(
        self,
        settings: AppSettings,
        scenarios: list[Scenario],
        operators: list[str],
        providers: list[str],
        *,
        theme: str = "dark",
        provider_override: AIProvider | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._scenarios = scenarios
        self._operators = operators
        self._providers = providers
        self._theme = theme
        self._provider_override = provider_override
        self._worker: AIWorker | None = None
        self._extracted: dict[str, Any] | None = None
        self._dot_phase = 0

        self.setWindowTitle("AI Auto-Fill — Extract from Teams Message")
        self.resize(680, 540)

        self._dot_timer = QTimer(self)
        self._dot_timer.setInterval(340)
        self._dot_timer.timeout.connect(self._tick_loading_label)

        self._build_ui()

    @property
    def extracted_data(self) -> dict[str, Any] | None:
        return self._extracted

    @property
    def should_apply_scenario(self) -> bool:
        return self.apply_scenario_chk.isChecked()

    def _build_ui(self) -> None:
        t = get_tokens(self._theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel("AI Auto-Fill from Teams Message")
        title.setProperty("role", "pageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        cmd_label = (self._settings.ai_cli_command or "agy").strip()
        if len(cmd_label) > 36:
            cmd_label = cmd_label[:33] + "..."
        self.backend_badge = QLabel(cmd_label)
        self.backend_badge.setProperty("mono", True)
        self.backend_badge.setStyleSheet(
            f"background-color: {t['accent_tint']}; color: {t['accent']}; "
            f"border: 1px solid {t['accent_border']}; border-radius: 5px; "
            "padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )
        hdr.addWidget(self.backend_badge)
        layout.addLayout(hdr)

        sub = QLabel(
            "Paste the raw operator chat or ticket excerpt below. The configured CLI extracts IDs, "
            "operator, provider, amounts, timestamp, and matching scenario via strict JSON schema."
        )
        sub.setProperty("role", "pageSubtitle")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        # Input header + Paste Clipboard chip
        in_hdr = QHBoxLayout()
        lbl = QLabel("RAW OPERATOR MESSAGE / TEAMS EXCERPT")
        lbl.setProperty("role", "fieldLabel")
        in_hdr.addWidget(lbl)
        in_hdr.addStretch()

        self.paste_btn = QPushButton("Paste Clipboard")
        self.paste_btn.setProperty("chip", True)
        self.paste_btn.setIcon(make_icon("clipboard", t["muted"], 13))
        self.paste_btn.clicked.connect(self._paste_from_clipboard)
        in_hdr.addWidget(self.paste_btn)
        layout.addLayout(in_hdr)

        self.input_edit = QPlainTextEdit()
        self.input_edit.setMinimumHeight(135)
        self.input_edit.setPlaceholderText(
            "Example:\n"
            "TechBridge (21:14): Hi team, player 1462237 has a balance discrepancy on Crazy Time "
            "(Round R-99210, Evolution, ~5400 EUR net win over 30 days). Please check."
        )
        layout.addWidget(self.input_edit, 1)

        # Options + Extract trigger row
        opt_row = QHBoxLayout()
        opt_row.setSpacing(10)
        self.apply_scenario_chk = QCheckBox("Auto-apply suggested matching scenario")
        self.apply_scenario_chk.setChecked(True)
        opt_row.addWidget(self.apply_scenario_chk)
        opt_row.addStretch()

        self.extract_btn = QPushButton("Extract with AI  [Ctrl+Enter]")
        self.extract_btn.setProperty("variant", "primary")
        self.extract_btn.setIcon(make_icon("spark", t["accent_ink"], 14))
        self.extract_btn.setMinimumHeight(34)
        self.extract_btn.clicked.connect(self.start_extraction)
        opt_row.addWidget(self.extract_btn)
        layout.addLayout(opt_row)

        # Status line (for errors or live status)
        self.status_lbl = QLabel("")
        self.status_lbl.setProperty("mono", True)
        self.status_lbl.setWordWrap(True)
        self.status_lbl.hide()
        layout.addWidget(self.status_lbl)

        # Structured Preview Card (revealed once AI returns JSON)
        self.preview_card = QFrame()
        self.preview_card.setProperty("panel", True)
        pc_l = QVBoxLayout(self.preview_card)
        pc_l.setContentsMargins(12, 10, 12, 10)
        pc_l.setSpacing(6)

        pc_hdr = QHBoxLayout()
        self.preview_title = QLabel("EXTRACTED FIELDS PREVIEW")
        self.preview_title.setProperty("role", "sectionLabel")
        self.preview_meta = QLabel("")
        self.preview_meta.setProperty("mono", True)
        self.preview_meta.setStyleSheet(f"color: {t['accent']}; font-size: 11px; font-weight: 600;")
        pc_hdr.addWidget(self.preview_title)
        pc_hdr.addStretch()
        pc_hdr.addWidget(self.preview_meta)
        pc_l.addLayout(pc_hdr)

        self.confidence_lbl = QLabel("")
        self.confidence_lbl.setWordWrap(True)
        self.confidence_lbl.setProperty("role", "pageSubtitle")
        pc_l.addWidget(self.confidence_lbl)

        self.preview_grid = QGridLayout()
        self.preview_grid.setHorizontalSpacing(12)
        self.preview_grid.setVerticalSpacing(5)
        self.preview_grid.setColumnStretch(1, 1)
        self.preview_grid.setColumnStretch(3, 1)
        pc_l.addLayout(self.preview_grid)

        self.preview_card.hide()
        layout.addWidget(self.preview_card)

        # Footer Buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)

        self.apply_btn = QPushButton("Apply to Quick Case")
        self.apply_btn.setProperty("variant", "primary")
        self.apply_btn.setIcon(make_icon("check_plain", t["accent_ink"], 14))
        self.apply_btn.setMinimumHeight(34)
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.apply_btn)
        layout.addLayout(btn_row)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._shortcut_run_or_apply)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._shortcut_run_or_apply)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=125, start_opacity=0.72)
        self.input_edit.setFocus()

    def _shortcut_run_or_apply(self) -> None:
        if self._extracted is not None and self.apply_btn.isEnabled():
            self.accept()
        else:
            self.start_extraction()

    def _paste_from_clipboard(self) -> None:
        cb = QGuiApplication.clipboard()
        txt = cb.text().strip() if cb is not None else ""
        if not txt:
            shake_widget(self.paste_btn, amplitude=4.0, duration_ms=220)
            self._set_status("Clipboard is empty.", "warn")
            return
        self.input_edit.setPlainText(txt)
        flash_button_confirm(self.paste_btn, "Pasted", kind="ok", duration_ms=950, theme=self._theme)
        pulse_widget(self.input_edit, "ok", self._theme, duration_ms=360, radius=6.0)

    def _set_status(self, message: str, kind: str = "info") -> None:
        t = get_tokens(self._theme)
        color = (
            t["crimson"]
            if kind == "error"
            else (t["amber"] if kind == "warn" else (t["accent"] if kind == "ok" else t["muted"]))
        )
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 11.5px; font-weight: 500;")
        self.status_lbl.setText(message)
        self.status_lbl.show()

    def _tick_loading_label(self) -> None:
        self._dot_phase = (self._dot_phase + 1) % 4
        dots = "." * max(1, self._dot_phase)
        self.extract_btn.setText(f"Extracting{dots}")

    def start_extraction(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        raw_msg = self.input_edit.toPlainText().strip()
        if not raw_msg:
            shake_widget(self.input_edit, amplitude=4.5, duration_ms=240)
            pulse_widget(self.input_edit, "warn", self._theme, duration_ms=400, radius=6.0)
            self._set_status("Paste an operator message first before extracting.", "warn")
            self.input_edit.setFocus()
            return

        provider = self._provider_override or create_ai_provider(self._settings, timeout_seconds=45)
        if not provider.is_available():
            shake_widget(self.extract_btn, amplitude=4.0, duration_ms=230)
            self._set_status(
                "AI CLI not found on PATH. Check Scenarios & Settings -> AI Connector.",
                "error",
            )
            return

        req = build_extract_ticket_request(
            raw_msg,
            scenarios=self._scenarios,
            operators=self._operators,
            providers=self._providers,
        )

        self._extracted = None
        self.apply_btn.setEnabled(False)
        self.extract_btn.setEnabled(False)
        self._dot_phase = 1
        self.extract_btn.setText("Extracting.")
        self._dot_timer.start()
        self._set_status("Running AI CLI structured extraction...", "info")

        self._worker = AIWorker(provider, req, self)
        self._worker.completed.connect(self._on_extraction_done)
        self._worker.start()

    def _on_extraction_done(self, response: AIResponse) -> None:
        if not shiboken6.isValid(self):
            return
        self._dot_timer.stop()
        self.extract_btn.setEnabled(True)
        self.extract_btn.setText("Re-extract  [Ctrl+Enter]")

        if not response.ok or not isinstance(response.structured_output, dict):
            err = response.error or "AI CLI did not return structured fields."
            self._set_status(f"Extraction failed: {err}", "error")
            shake_widget(self.status_lbl, amplitude=4.0, duration_ms=240)
            return

        data = response.structured_output
        self._extracted = data
        self._render_preview(data, response.duration_seconds)
        self.status_lbl.hide()
        self.apply_btn.setEnabled(True)
        self.apply_btn.setFocus()

    def _render_preview(self, data: dict[str, Any], duration: float | None) -> None:
        while self.preview_grid.count():
            item = self.preview_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        t = get_tokens(self._theme)
        populated: list[tuple[str, str]] = []
        for key, label in _DISPLAY_FIELDS:
            val = str(data.get(key, "") or "").strip()
            if val:
                populated.append((label, val))

        dur_txt = f"{duration:.1f}s" if duration is not None else "ready"
        self.preview_meta.setText(f"{len(populated)} field(s) • {dur_txt}")
        note = str(data.get("confidence_note", "") or "").strip()
        if note:
            self.confidence_lbl.setText(note)
            self.confidence_lbl.show()
        else:
            self.confidence_lbl.hide()

        if not populated:
            empty_lbl = QLabel("No concrete ticket fields detected in the message.")
            empty_lbl.setProperty("role", "hint")
            self.preview_grid.addWidget(empty_lbl, 0, 0)
        else:
            cols = 2
            for idx, (label, val) in enumerate(populated):
                r = idx // cols
                c = (idx % cols) * 2
                k_lbl = QLabel(f"{label}:")
                k_lbl.setProperty("role", "fieldLabel")
                v_lbl = QLabel(val)
                v_lbl.setProperty("mono", True)
                v_lbl.setWordWrap(True)
                v_lbl.setStyleSheet(f"color: {t['ink']}; font-size: 12px;")
                self.preview_grid.addWidget(k_lbl, r, c, Qt.AlignmentFlag.AlignTop)
                self.preview_grid.addWidget(v_lbl, r, c + 1, Qt.AlignmentFlag.AlignTop)

        self.preview_card.show()
        pulse_widget(self.preview_card, "ok", self._theme, duration_ms=420, radius=8.0)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._dot_timer.stop()
        if self._worker is not None and self._worker.isRunning():
            try:
                self._worker.completed.disconnect(self._on_extraction_done)
            except RuntimeError:
                pass
            self._worker.wait(500)
        super().closeEvent(event)
