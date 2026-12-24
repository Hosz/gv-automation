"""Modal dialog for multimodal AI Auto-Fill: Teams message + Analyst context + Screenshots."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication, QImage, QKeyEvent, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.config import normalize_escalated_to
from app.db.database import Database
from app.db.models import AppSettings, Scenario
from app.services.ai.base import AIProvider, AIResponse
from app.services.ai.tasks import build_extract_ticket_request
from app.services.ai.worker import AIWorker, create_ai_provider
from app.services.sheet_learning import find_similar_knowledge_cases
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

_DISPLAY_FIELDS: list[tuple[str, str]] = [
    ("ticket_id", "Ticket ID"),
    ("case_date", "Case Date"),
    ("operator_name", "Operator"),
    ("provider", "Provider"),
    ("player_id", "Player ID"),
    ("round_id", "Round ID"),
    ("game_name", "Game"),
    ("amount_eur", "Amount EUR"),
    ("money_involved", "Money / Balance"),
    ("operator_msg_time", "Op Msg Time"),
    ("suggested_scenario_code", "Suggested Scenario"),
    ("case_state", "Case State"),
    ("actions_taken", "Actions Taken"),
    ("escalated_to", "Escalated To"),
    ("where_issue_sits", "Where Issue Sits"),
    ("issue_summary", "Issue Summary"),
    ("next_action", "Next Action"),
]


class _ScreenshotChip(QFrame):
    """Compact tactile thumbnail chip representing an attached screenshot."""

    removed = Signal(str)

    def __init__(self, image_path: Path, theme: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = image_path
        t = get_tokens(theme)
        self.setObjectName("ScreenshotChip")
        self.setStyleSheet(
            f"QFrame#ScreenshotChip {{ background-color: {t['control']}; "
            f"border: 1px solid {t['border_strong']}; border-radius: 6px; }}"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(6, 5, 6, 5)
        row.setSpacing(7)

        thumb = QLabel()
        thumb.setFixedSize(40, 40)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet(
            f"background-color: {t['canvas']}; border: 1px solid {t['border']}; border-radius: 4px;"
        )
        pm = QPixmap(str(image_path))
        if not pm.isNull():
            thumb.setPixmap(
                pm.scaled(
                    38,
                    38,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            dim_tip = f"{image_path.name} ({pm.width()}x{pm.height()}px)"
        else:
            thumb.setPixmap(make_icon("image", t["muted"], 18).pixmap(18, 18))
            dim_tip = image_path.name
        self.setToolTip(dim_tip)
        row.addWidget(thumb)

        meta = QVBoxLayout()
        meta.setSpacing(1)
        short_name = image_path.name
        if len(short_name) > 18:
            short_name = short_name[:15] + "..."
        name_lbl = QLabel(short_name)
        name_lbl.setProperty("mono", True)
        name_lbl.setStyleSheet(f"color: {t['ink']}; font-size: 11px; font-weight: 600; background: transparent;")
        size_kb = max(1, image_path.stat().st_size // 1024) if image_path.exists() else 0
        sub_lbl = QLabel(f"{size_kb} KB")
        sub_lbl.setProperty("mono", True)
        sub_lbl.setStyleSheet(f"color: {t['hint']}; font-size: 10px; background: transparent;")
        meta.addWidget(name_lbl)
        meta.addWidget(sub_lbl)
        row.addLayout(meta)

        rm_btn = QPushButton()
        rm_btn.setFixedSize(22, 22)
        rm_btn.setProperty("variant", "ghost")
        rm_btn.setToolTip("Remove screenshot")
        rm_btn.setIcon(make_icon("x", t["muted"], 12))
        rm_btn.setStyleSheet("padding: 0px;")
        rm_btn.clicked.connect(lambda: self.removed.emit(str(self._path)))
        row.addWidget(rm_btn)


class AIExtractDialog(QDialog):
    """Paste Teams text, analyst context/notes, and/or screenshots to extract fields via AI CLI."""

    def __init__(
        self,
        settings: AppSettings,
        scenarios: list[Scenario],
        operators: list[str],
        providers: list[str],
        *,
        db: Database | None = None,
        theme: str = "dark",
        provider_override: AIProvider | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._settings = settings
        self._scenarios = scenarios
        self._operators = operators
        self._providers = providers
        self._theme = theme
        self._provider_override = provider_override
        self._worker: AIWorker | None = None
        self._extracted: dict[str, Any] | None = None
        self._dot_phase = 0
        self._image_paths: list[Path] = []
        self._temp_dir = Path(tempfile.mkdtemp(prefix="gv_ai_prints_"))
        self._paste_counter = 0

        self.setWindowTitle("AI Auto-Fill — Context, Prints & Teams Extraction")
        self.resize(760, 700)
        self.setAcceptDrops(True)

        self._dot_timer = QTimer(self)
        self._dot_timer.setInterval(340)
        self._dot_timer.timeout.connect(self._tick_loading_label)

        self._build_ui()

    @property
    def extracted_data(self) -> dict[str, Any] | None:
        return self._extracted

    @property
    def attached_images(self) -> list[str]:
        return [str(p) for p in self._image_paths]

    @property
    def should_apply_scenario(self) -> bool:
        return self.apply_scenario_chk.isChecked()

    @property
    def should_apply_context_texts(self) -> bool:
        return self.apply_context_texts_chk.isChecked()

    def _build_ui(self) -> None:
        t = get_tokens(self._theme)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel("AI Auto-Fill (Teams, Context & Prints)")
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
        if self._db is not None and self._settings.ai_use_sheet_memory:
            k_cnt = self._db.count_knowledge_cases()
            r_cnt = len(self._db.list_learned_rules(active_only=True))
            if k_cnt > 0 or r_cnt > 0:
                mem_badge = QLabel(f"Memory: {k_cnt} cases · {r_cnt} rules")
                mem_badge.setProperty("mono", True)
                mem_badge.setToolTip(
                    "Active Sheet Memory: similar approved Backlog Cases and learned QA rules are automatically injected into AI extraction."
                )
                mem_badge.setStyleSheet(
                    f"background-color: {t['sky_bg']}; color: {t['sky']}; "
                    f"border: 1px solid {t['sky_border']}; border-radius: 5px; "
                    "padding: 3px 8px; font-size: 11px; font-weight: 600;"
                )
                hdr.addWidget(mem_badge)
        outer.addLayout(hdr)

        sub = QLabel(
            "Provide an operator message, your own Backoffice notes/context (PT or EN), and/or screenshots "
            "(Ctrl+V, Paste Print, or drag & drop). Any combination works."
        )
        sub.setProperty("role", "pageSubtitle")
        sub.setWordWrap(True)
        outer.addWidget(sub)

        # Scrollable main body so preview + screenshots never clip on smaller screens
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(9)

        # 1. Raw Operator Message
        in_hdr = QHBoxLayout()
        lbl = QLabel("OPERATOR MESSAGE / TEAMS EXCERPT (OPTIONAL)")
        lbl.setProperty("role", "fieldLabel")
        in_hdr.addWidget(lbl)
        in_hdr.addStretch()

        self.paste_btn = QPushButton("Paste Text")
        self.paste_btn.setProperty("chip", True)
        self.paste_btn.setIcon(make_icon("clipboard", t["muted"], 13))
        self.paste_btn.clicked.connect(self._paste_text_from_clipboard)
        in_hdr.addWidget(self.paste_btn)
        layout.addLayout(in_hdr)

        self.input_edit = QPlainTextEdit()
        self.input_edit.setFixedHeight(78)
        self.input_edit.setPlaceholderText(
            "Paste the operator message here (optional if using prints or context below)..."
        )
        layout.addWidget(self.input_edit)

        # 2. Analyst Notes / Extra Context
        ctx_hdr = QHBoxLayout()
        ctx_lbl = QLabel("ANALYST NOTES / EXTRA CONTEXT (OPTIONAL — PT OR EN)")
        ctx_lbl.setProperty("role", "fieldLabel")
        ctx_hdr.addWidget(ctx_lbl)
        ctx_hdr.addStretch()
        ctx_hint = QLabel("Fills State, Actions, Reasoning & Reply")
        ctx_hint.setProperty("role", "hint")
        ctx_hdr.addWidget(ctx_hint)
        layout.addLayout(ctx_hdr)

        self.context_edit = QPlainTextEdit()
        self.context_edit.setFixedHeight(74)
        self.context_edit.setPlaceholderText(
            "Example: Checked Backoffice — first wager timed out at 21:10 UTC, retry failed with ISF. "
            "Operator side issue, closing case and sending screenshots. (Or paste log notes / instructions)"
        )
        layout.addWidget(self.context_edit)

        self.input_edit.installEventFilter(self)
        self.context_edit.installEventFilter(self)

        # 3. Screenshots / Prints Strip
        self.prints_panel = QFrame()
        self.prints_panel.setProperty("panel", True)
        pr_l = QVBoxLayout(self.prints_panel)
        pr_l.setContentsMargins(10, 8, 10, 8)
        pr_l.setSpacing(6)

        pr_hdr = QHBoxLayout()
        pr_hdr.setSpacing(6)
        pr_lbl = QLabel("SCREENSHOTS / PRINTS")
        pr_lbl.setProperty("role", "sectionLabel")
        pr_hdr.addWidget(pr_lbl)

        self.prints_count_lbl = QLabel("0 attached")
        self.prints_count_lbl.setProperty("mono", True)
        self.prints_count_lbl.setProperty("role", "hint")
        pr_hdr.addWidget(self.prints_count_lbl)
        pr_hdr.addStretch()

        self.paste_print_btn = QPushButton("Paste Print")
        self.paste_print_btn.setProperty("chip", True)
        self.paste_print_btn.setIcon(make_icon("image", t["accent"], 13))
        self.paste_print_btn.setToolTip("Attach screenshot currently in your clipboard (Ctrl+V)")
        self.paste_print_btn.clicked.connect(self.paste_image_from_clipboard)
        pr_hdr.addWidget(self.paste_print_btn)

        self.add_files_btn = QPushButton("Add Image(s)")
        self.add_files_btn.setProperty("chip", True)
        self.add_files_btn.setIcon(make_icon("plus", t["muted"], 12))
        self.add_files_btn.clicked.connect(self._pick_image_files)
        pr_hdr.addWidget(self.add_files_btn)

        self.clear_prints_btn = QPushButton("Clear")
        self.clear_prints_btn.setProperty("variant", "ghost")
        self.clear_prints_btn.setFixedHeight(26)
        self.clear_prints_btn.clicked.connect(self._clear_images)
        self.clear_prints_btn.hide()
        pr_hdr.addWidget(self.clear_prints_btn)
        pr_l.addLayout(pr_hdr)

        self.prints_empty_lbl = QLabel(
            "No prints attached yet — take a screenshot and press Ctrl+V, click 'Paste Print', or drop PNG/JPG files here."
        )
        self.prints_empty_lbl.setProperty("role", "hint")
        self.prints_empty_lbl.setWordWrap(True)
        pr_l.addWidget(self.prints_empty_lbl)

        self.prints_chips_wrap = QWidget()
        self.prints_chips_wrap.setProperty("transparent", True)
        self.prints_chips_layout = QHBoxLayout(self.prints_chips_wrap)
        self.prints_chips_layout.setContentsMargins(0, 2, 0, 2)
        self.prints_chips_layout.setSpacing(6)
        self.prints_chips_layout.addStretch()
        self.prints_chips_wrap.hide()
        pr_l.addWidget(self.prints_chips_wrap)

        layout.addWidget(self.prints_panel)

        # 4. Options + Extract Trigger Row
        opt_row = QHBoxLayout()
        opt_row.setSpacing(10)

        chk_col = QVBoxLayout()
        chk_col.setSpacing(4)
        self.apply_scenario_chk = QCheckBox("Auto-apply suggested matching scenario")
        self.apply_scenario_chk.setChecked(True)
        self.apply_context_texts_chk = QCheckBox(
            "Apply Reasoning / Reply drafted from analyst context && prints"
        )
        self.apply_context_texts_chk.setChecked(True)
        chk_col.addWidget(self.apply_scenario_chk)
        chk_col.addWidget(self.apply_context_texts_chk)
        opt_row.addLayout(chk_col, 1)

        self.extract_btn = QPushButton("Extract with AI  [Ctrl+Enter]")
        self.extract_btn.setProperty("variant", "primary")
        self.extract_btn.setIcon(make_icon("spark", t["accent_ink"], 14))
        self.extract_btn.setMinimumHeight(36)
        self.extract_btn.clicked.connect(self.start_extraction)
        opt_row.addWidget(self.extract_btn)
        layout.addLayout(opt_row)

        # Status line
        self.status_lbl = QLabel("")
        self.status_lbl.setProperty("mono", True)
        self.status_lbl.setWordWrap(True)
        self.status_lbl.hide()
        layout.addWidget(self.status_lbl)

        # 5. Structured Preview Card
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

        self.preview_texts_lbl = QLabel("")
        self.preview_texts_lbl.setWordWrap(True)
        self.preview_texts_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 11.5px;")
        self.preview_texts_lbl.hide()
        pc_l.addWidget(self.preview_texts_lbl)

        self.preview_card.hide()
        layout.addWidget(self.preview_card)
        layout.addStretch()

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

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
        outer.addLayout(btn_row)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._shortcut_run_or_apply)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._shortcut_run_or_apply)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=125, start_opacity=0.72)
        self.input_edit.setFocus()

    # ── Clipboard Image Paste & Drag-and-Drop ──────────────────────────────

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            if watched is getattr(self, "input_edit", None) or watched is getattr(
                self, "context_edit", None
            ):
                if isinstance(event, QKeyEvent) and event.matches(QKeySequence.StandardKey.Paste):
                    if self._clipboard_has_image_payload():
                        self.paste_image_from_clipboard()
                        return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.matches(QKeySequence.StandardKey.Paste) and self._clipboard_has_image_payload():
            self.paste_image_from_clipboard()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        md = event.mimeData()
        if md is not None and md.hasUrls():
            if any(
                url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in _IMAGE_EXTS
                for url in md.urls()
            ):
                event.acceptProposedAction()
                pulse_widget(self.prints_panel, "info", self._theme, duration_ms=300, radius=8.0)
                return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        md = event.mimeData()
        if md is not None and md.hasUrls():
            added = 0
            for url in md.urls():
                if url.isLocalFile():
                    p = Path(url.toLocalFile())
                    if p.suffix.lower() in _IMAGE_EXTS and p.is_file():
                        if self.add_image_file(p):
                            added += 1
            if added:
                event.acceptProposedAction()
                pulse_widget(self.prints_panel, "ok", self._theme, duration_ms=420, radius=8.0)
                self._set_status(f"Attached {added} dropped screenshot(s).", "ok")
                return
        super().dropEvent(event)

    @staticmethod
    def _clipboard_has_image_payload() -> bool:
        cb = QGuiApplication.clipboard()
        if cb is None:
            return False
        md = cb.mimeData()
        if md is None:
            return False
        if md.hasImage():
            img = cb.image()
            if not img.isNull():
                return True
        if md.hasUrls() and not md.hasText():
            return any(
                u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in _IMAGE_EXTS
                for u in md.urls()
            )
        return False

    def _paste_text_from_clipboard(self) -> None:
        cb = QGuiApplication.clipboard()
        txt = cb.text().strip() if cb is not None else ""
        if not txt:
            if self._clipboard_has_image_payload():
                self.paste_image_from_clipboard()
                return
            shake_widget(self.paste_btn, amplitude=4.0, duration_ms=220)
            self._set_status("Clipboard has no text.", "warn")
            return
        self.input_edit.setPlainText(txt)
        flash_button_confirm(self.paste_btn, "Pasted", kind="ok", duration_ms=950, theme=self._theme)
        pulse_widget(self.input_edit, "ok", self._theme, duration_ms=360, radius=6.0)

    def paste_image_from_clipboard(self) -> bool:
        """Capture an image (or image file URLs) from the system clipboard and attach it."""
        cb = QGuiApplication.clipboard()
        if cb is None:
            return False
        md = cb.mimeData()
        if md is not None and md.hasImage():
            img: QImage = cb.image()
            if not img.isNull():
                self._paste_counter += 1
                target = self._temp_dir / f"print_{self._paste_counter}.png"
                if img.save(str(target), "PNG"):
                    self.add_image_file(target)
                    flash_button_confirm(
                        self.paste_print_btn, "Attached", kind="ok", duration_ms=1000, theme=self._theme
                    )
                    pulse_widget(self.prints_panel, "ok", self._theme, duration_ms=420, radius=8.0)
                    self._set_status(
                        f"Attached screenshot from clipboard ({img.width()}x{img.height()}px).", "ok"
                    )
                    return True

        if md is not None and md.hasUrls():
            added = 0
            for url in md.urls():
                if url.isLocalFile():
                    p = Path(url.toLocalFile())
                    if p.suffix.lower() in _IMAGE_EXTS and p.is_file():
                        if self.add_image_file(p):
                            added += 1
            if added:
                flash_button_confirm(
                    self.paste_print_btn, f"Attached {added}", kind="ok", duration_ms=1000, theme=self._theme
                )
                pulse_widget(self.prints_panel, "ok", self._theme, duration_ms=420, radius=8.0)
                return True

        shake_widget(self.paste_print_btn, amplitude=4.0, duration_ms=220)
        self._set_status("Clipboard does not contain an image screenshot.", "warn")
        return False

    def _pick_image_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Screenshot Image(s)",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not paths:
            return
        added = 0
        for raw in paths:
            p = Path(raw)
            if p.is_file() and self.add_image_file(p):
                added += 1
        if added:
            flash_button_confirm(
                self.add_files_btn, f"Added {added}", kind="ok", duration_ms=1000, theme=self._theme
            )
            pulse_widget(self.prints_panel, "ok", self._theme, duration_ms=420, radius=8.0)

    def add_image_file(self, path: Path | str) -> bool:
        p = Path(path)
        if not p.is_file():
            return False
        if p not in self._image_paths:
            self._image_paths.append(p)
            self._render_image_chips()
            return True
        return False

    def _remove_image(self, path_str: str) -> None:
        self._image_paths = [p for p in self._image_paths if str(p) != path_str]
        self._render_image_chips()

    def _clear_images(self) -> None:
        self._image_paths.clear()
        self._render_image_chips()

    def _render_image_chips(self) -> None:
        while self.prints_chips_layout.count():
            item = self.prints_chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        cnt = len(self._image_paths)
        self.prints_count_lbl.setText(f"{cnt} attached")
        self.clear_prints_btn.setVisible(cnt > 0)
        self.prints_empty_lbl.setVisible(cnt == 0)
        self.prints_chips_wrap.setVisible(cnt > 0)

        for img_path in self._image_paths:
            chip = _ScreenshotChip(img_path, self._theme, self.prints_chips_wrap)
            chip.removed.connect(self._remove_image)
            self.prints_chips_layout.addWidget(chip)
        self.prints_chips_layout.addStretch()

    # ── Extraction Execution & Preview ─────────────────────────────────────

    def _shortcut_run_or_apply(self) -> None:
        if self._extracted is not None and self.apply_btn.isEnabled():
            self.accept()
        else:
            self.start_extraction()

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
        prefix = "Analyzing prints" if self._image_paths else "Extracting"
        self.extract_btn.setText(f"{prefix}{dots}")

    def start_extraction(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        raw_msg = self.input_edit.toPlainText().strip()
        analyst_ctx = self.context_edit.toPlainText().strip()
        imgs = [str(p) for p in self._image_paths if p.is_file()]

        if not raw_msg and not analyst_ctx and not imgs:
            shake_widget(self.input_edit, amplitude=4.5, duration_ms=240)
            pulse_widget(self.input_edit, "warn", self._theme, duration_ms=400, radius=6.0)
            self._set_status(
                "Add a Teams message, analyst context/notes, or at least one screenshot first.",
                "warn",
            )
            self.input_edit.setFocus()
            return

        provider = self._provider_override or create_ai_provider(self._settings, timeout_seconds=60)
        if not provider.is_available():
            shake_widget(self.extract_btn, amplitude=4.0, duration_ms=230)
            self._set_status(
                "AI CLI not found on PATH. Check Scenarios & Settings -> AI Connector.",
                "error",
            )
            return

        similar_cases = []
        learned_rules = []
        if self._db is not None and self._settings.ai_use_sheet_memory:
            query_blob = f"{raw_msg}\n{analyst_ctx}".strip()
            if query_blob:
                similar_cases = find_similar_knowledge_cases(self._db, query_blob, limit=3)
            learned_rules = self._db.list_learned_rules(active_only=True)

        req = build_extract_ticket_request(
            raw_msg,
            scenarios=self._scenarios,
            operators=self._operators,
            providers=self._providers,
            analyst_context=analyst_ctx,
            image_paths=imgs,
            similar_cases=similar_cases,
            learned_rules=learned_rules,
        )

        self._extracted = None
        self.apply_btn.setEnabled(False)
        self.extract_btn.setEnabled(False)
        self._dot_phase = 1
        self.extract_btn.setText("Analyzing prints." if imgs else "Extracting.")
        self._dot_timer.start()
        if imgs:
            self._set_status(
                f"Sending context + {len(imgs)} screenshot(s) to AI CLI for multimodal extraction...",
                "info",
            )
        else:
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

        data = dict(response.structured_output)
        if "escalated_to" in data:
            data["escalated_to"] = normalize_escalated_to(str(data.get("escalated_to", "") or ""))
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

        reasoning = str(data.get("reasoning", "") or "").strip()
        conclusion = str(data.get("conclusion_draft", "") or "").strip()
        total_cnt = len(populated) + (1 if reasoning else 0) + (1 if conclusion else 0)

        dur_txt = f"{duration:.1f}s" if duration is not None else "ready"
        self.preview_meta.setText(f"{total_cnt} field(s) • {dur_txt}")
        note = str(data.get("confidence_note", "") or "").strip()
        if note:
            self.confidence_lbl.setText(note)
            self.confidence_lbl.show()
        else:
            self.confidence_lbl.hide()

        if not populated and not reasoning and not conclusion:
            empty_lbl = QLabel("No concrete ticket fields detected.")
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

        extra_blocks: list[str] = []
        if reasoning:
            extra_blocks.append(f"<b>Reasoning (Col K):</b> {reasoning}")
        if conclusion:
            snippet = conclusion if len(conclusion) <= 220 else conclusion[:217].rstrip() + "..."
            extra_blocks.append(f"<b>Draft Reply (Col L):</b> {snippet.replace(chr(10), ' ')}")
        if extra_blocks:
            self.preview_texts_lbl.setText("<br>".join(extra_blocks))
            self.preview_texts_lbl.show()
        else:
            self.preview_texts_lbl.hide()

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
        shutil.rmtree(self._temp_dir, ignore_errors=True)
        super().closeEvent(event)
