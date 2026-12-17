"""Modal dialog showing Onboarding Guide Template 3 (Escalation) ready to edit & copy."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services.clipboard_excel import copy_plain_text
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in
from app.ui.theme import get_tokens


class EscalationDialog(QDialog):
    """Quick preview & copy dialog for Internal/Provider Escalation (Template 3)."""

    def __init__(self, escalation_text: str, parent: QWidget | None = None, theme: str = "dark") -> None:
        super().__init__(parent)
        self.setWindowTitle("Escalation Template (Template 3)")
        self.resize(620, 380)
        t = get_tokens(theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("Escalation Summary (Onboarding Guide — Template 3)")
        title.setProperty("role", "pageTitle")
        layout.addWidget(title)

        hint = QLabel(
            "Reminder: When escalating to a Provider, use Internal Player ID and UTC timestamps. "
            "Internal escalations may include full provider logs."
        )
        hint.setProperty("role", "pageSubtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.editor = QPlainTextEdit()
        self.editor.setProperty("mono", True)
        self.editor.setPlainText(escalation_text)
        layout.addWidget(self.editor, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)

        copy_btn = QPushButton("Copy Escalation for Teams")
        copy_btn.setProperty("variant", "primary")
        copy_btn.setIcon(make_icon("copy", t["accent_ink"], 14))
        copy_btn.setMinimumHeight(34)
        copy_btn.clicked.connect(self._copy_and_close)

        btn_row.addWidget(close_btn)
        btn_row.addWidget(copy_btn)
        layout.addLayout(btn_row)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=125, start_opacity=0.72)

    def _copy_and_close(self) -> None:
        copy_plain_text(self.editor.toPlainText().strip())
        self.accept()
