"""Tela 3 — Shift Queue, Read-Only Live Sheet View & Handover Composer."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.config import DEFAULT_WATCH_DIR
from app.db.database import Database
from app.db.models import AppSettings, CaseRecord, SheetCaseRow
from app.services.clipboard_excel import (
    build_excel_followup_rows,
    build_excel_main_rows,
    copy_plain_text,
    copy_rows_to_clipboard,
)
from app.services.handover import (
    export_cases_to_csv,
    generate_escalation_template,
    generate_shift_handover,
)
from app.services.sheet_sync import SheetSnapshot
from app.services.template_engine import current_shift_date_str
from app.ui.icons import make_icon
from app.ui.motion import (
    animate_fade_in,
    flash_button_confirm,
    pulse_widget,
    set_button_base_icon,
    set_button_base_text,
)
from app.ui.theme import get_tokens


class ShiftQueueView(QWidget):
    """Local Shift Queue + Read-Only Live Sheet View (Watch Folder) + Handover & Escalation composer."""

    editCaseRequested = Signal(int)
    loadSheetRowRequested = Signal(object)  # emits SheetCaseRow
    reloadSheetRequested = Signal()
    syncClipboardRequested = Signal(str)
    queueChanged = Signal()
    toastRequested = Signal(str, str)

    def __init__(
        self, db: Database, settings: AppSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._theme = settings.theme
        self._source_mode = "local"  # local | sheet
        self._filter_mode = "all_today"  # all_today | open | closed | history
        self._sheet_filter = "open"  # open | live | mine | alerts | all
        self._composer_mode = "handover"  # handover | escalation
        self._cases: list[CaseRecord] = []
        self._row_checks: list[tuple[QCheckBox, CaseRecord]] = []
        self._sheet_snapshot = SheetSnapshot()
        self._watch_dir: Path = Path(settings.sheet_watch_dir or str(DEFAULT_WATCH_DIR))
        self._ui_ready = False

        self._build_ui()
        self._apply_static_theme_styles()
        self.reload()
        self._ui_ready = True

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header Row with Source Mode Switcher (My Shift Queue | Live Sheet View Read-Only)
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        title = QLabel("Shift Queue & Handover")
        title.setProperty("role", "pageTitle")
        hdr.addWidget(title)

        self.shift_info_badge = QLabel(
            f"Shift: {current_shift_date_str()} ({self.settings.default_shift})"
        )
        self.shift_info_badge.setProperty("mono", True)
        hdr.addWidget(self.shift_info_badge)
        hdr.addStretch()

        # Source toggle
        self._src_group = QButtonGroup(self)
        self._src_group.setExclusive(True)
        self.btn_src_local = QPushButton("My Local Queue")
        self.btn_src_local.setCheckable(True)
        self.btn_src_local.setChecked(True)
        self.btn_src_local.setProperty("chip", True)
        self.btn_src_local.clicked.connect(lambda: self._switch_source("local"))

        self.btn_src_sheet = QPushButton("Live Sheet View (Read-Only)")
        self.btn_src_sheet.setCheckable(True)
        self.btn_src_sheet.setProperty("chip", True)
        self.btn_src_sheet.clicked.connect(lambda: self._switch_source("sheet"))

        self._src_group.addButton(self.btn_src_local)
        self._src_group.addButton(self.btn_src_sheet)
        hdr.addWidget(self.btn_src_local)
        hdr.addWidget(self.btn_src_sheet)
        root.addLayout(hdr)

        # Asymmetric Two-Pane Workspace (Left: Stacked Local/Sheet Tables | Right: Handover/Escalation)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        root.addWidget(splitter, 1)

        # ── Left Pane Stack ──
        self.left_stack = QStackedWidget()
        self.left_stack.addWidget(self._build_local_queue_pane())
        self.left_stack.addWidget(self._build_sheet_view_pane())
        splitter.addWidget(self.left_stack)

        # ── Right Pane: Live Handover & Escalation Composer ──
        right = QFrame()
        right.setProperty("panel", True)
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(12, 12, 12, 12)
        right_l.setSpacing(8)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self._comp_group = QButtonGroup(self)
        self._comp_group.setExclusive(True)
        self.btn_handover_tab = QPushButton("Shift Handover (Template 4)")
        self.btn_handover_tab.setCheckable(True)
        self.btn_handover_tab.setChecked(True)
        self.btn_handover_tab.setProperty("chip", True)
        self.btn_handover_tab.clicked.connect(lambda: self._set_composer_mode("handover"))

        self.btn_esc_tab = QPushButton("Escalation (Template 3)")
        self.btn_esc_tab.setCheckable(True)
        self.btn_esc_tab.setProperty("chip", True)
        self.btn_esc_tab.clicked.connect(lambda: self._set_composer_mode("escalation"))

        self._comp_group.addButton(self.btn_handover_tab)
        self._comp_group.addButton(self.btn_esc_tab)
        mode_row.addWidget(self.btn_handover_tab, 1)
        mode_row.addWidget(self.btn_esc_tab, 1)
        right_l.addLayout(mode_row)

        self.include_sheet_in_handover_chk = QCheckBox(
            "Include Open/Pending cases from Live Sheet in Handover"
        )
        self.include_sheet_in_handover_chk.setChecked(True)
        self.include_sheet_in_handover_chk.toggled.connect(self.refresh_composer)
        right_l.addWidget(self.include_sheet_in_handover_chk)

        self.composer_hint = QLabel(
            "Auto-built from today's local shift cases + open cases in Live Sheet."
        )
        self.composer_hint.setProperty("role", "hint")
        self.composer_hint.setWordWrap(True)
        right_l.addWidget(self.composer_hint)

        self.composer_edit = QPlainTextEdit()
        self.composer_edit.setProperty("mono", True)
        right_l.addWidget(self.composer_edit, 1)

        comp_btns = QHBoxLayout()
        comp_btns.setSpacing(8)
        self.reset_composer_btn = QPushButton("Refresh Auto-Fill")
        self.reset_composer_btn.clicked.connect(self._on_refresh_composer_clicked)
        self.copy_composer_btn = QPushButton("Copy Handover for Teams")
        self.copy_composer_btn.setProperty("variant", "primary")
        self.copy_composer_btn.setMinimumHeight(34)
        self.copy_composer_btn.clicked.connect(self._copy_composer)
        comp_btns.addWidget(self.reset_composer_btn)
        comp_btns.addWidget(self.copy_composer_btn, 1)
        right_l.addLayout(comp_btns)

        splitter.addWidget(right)
        splitter.setSizes([790, 320])

    def _build_local_queue_pane(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("panel", True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Filters + Search + Export
        bar = QHBoxLayout()
        bar.setSpacing(5)
        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        self._filter_btns: dict[str, QPushButton] = {}
        for key, label in [
            ("all_today", "All Today"),
            ("open", "Open / Pending"),
            ("closed", "Closed"),
            ("history", "Full History"),
        ]:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setProperty("chip", True)
            if key == self._filter_mode:
                b.setChecked(True)
            b.clicked.connect(lambda checked, k=key: self._set_filter(k))
            self._filter_group.addButton(b)
            self._filter_btns[key] = b
            bar.addWidget(b)

        self.search_input = QLineEdit()
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setPlaceholderText("Filter Ticket ID, Operator, Issue...")
        self.search_input.textChanged.connect(self._render_table)
        bar.addWidget(self.search_input, 1)

        export_btn = QPushButton("Export CSV")
        export_btn.clicked.connect(self._export_csv)
        bar.addWidget(export_btn)
        layout.addLayout(bar)

        tbl_hdr = QHBoxLayout()
        th_l = QLabel("MY SHIFT CASES (LOCAL SQLITE — COLS A-P & AS-AZ)")
        th_l.setProperty("role", "sectionLabel")
        tbl_hdr.addWidget(th_l)
        tbl_hdr.addStretch()
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.setProperty("chip", True)
        self.select_all_btn.clicked.connect(self._toggle_select_all)
        tbl_hdr.addWidget(self.select_all_btn)
        layout.addLayout(tbl_hdr)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["", "State", "Ticket ID", "Operator", "Issue Summary", "Timeline (Col O)", "Actions"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.itemSelectionChanged.connect(self._on_row_selected)

        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(28)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 34)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 96)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 114)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(3, 86)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(5, 132)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(6, 148)
        layout.addWidget(self.table, 1)

        batch_row = QHBoxLayout()
        batch_row.setSpacing(8)
        self.selected_count_lbl = QLabel("0 row(s) selected")
        self.selected_count_lbl.setProperty("mono", True)
        self.selected_count_lbl.setProperty("role", "hint")
        batch_row.addWidget(self.selected_count_lbl)
        batch_row.addStretch()

        self.batch_copy_main_btn = QPushButton("Copy Selected (A-P)")
        self.batch_copy_main_btn.clicked.connect(self._batch_copy_main)
        self.batch_copy_fu_btn = QPushButton("Copy Selected Follow-ups (AS-AZ)")
        self.batch_copy_fu_btn.setProperty("variant", "amber")
        self.batch_copy_fu_btn.clicked.connect(self._batch_copy_followup)
        batch_row.addWidget(self.batch_copy_main_btn)
        batch_row.addWidget(self.batch_copy_fu_btn)
        layout.addLayout(batch_row)
        return panel

    def _build_sheet_view_pane(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("panel", True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Watch Folder Status Banner
        self.sheet_status_bar = QFrame()
        self.sheet_status_bar.setObjectName("ReminderStrip")
        sb_l = QHBoxLayout(self.sheet_status_bar)
        sb_l.setContentsMargins(10, 6, 10, 6)
        sb_l.setSpacing(8)

        self.sheet_status_lbl = QLabel("Watching sheet_sync/ — drop Backlog Cases .xlsx or .csv here")
        self.sheet_status_lbl.setProperty("mono", True)
        self.sheet_status_lbl.setStyleSheet("font-size: 11.5px; background: transparent;")
        self.sheet_status_lbl.setWordWrap(True)
        sb_l.addWidget(self.sheet_status_lbl, 1)

        self.open_dir_btn = QPushButton("Open Folder")
        self.open_dir_btn.setProperty("chip", True)
        self.open_dir_btn.setToolTip("Open the watched sheet_sync folder in your file manager")
        self.open_dir_btn.clicked.connect(self._open_watch_folder)

        self.reload_sheet_btn = QPushButton("Reload")
        self.reload_sheet_btn.setProperty("chip", True)
        self.reload_sheet_btn.clicked.connect(self._on_reload_sheet_clicked)

        self.paste_sync_btn = QPushButton("Sync Clipboard")
        self.paste_sync_btn.setProperty("chip", True)
        self.paste_sync_btn.setToolTip("Parse rows copied directly (Ctrl+C) from Excel Online")
        self.paste_sync_btn.clicked.connect(self._trigger_clipboard_sync)

        sb_l.addWidget(self.open_dir_btn)
        sb_l.addWidget(self.reload_sheet_btn)
        sb_l.addWidget(self.paste_sync_btn)
        layout.addWidget(self.sheet_status_bar)

        # Sheet Filter Bar
        fbar = QHBoxLayout()
        fbar.setSpacing(5)
        self._sh_filter_group = QButtonGroup(self)
        self._sh_filter_group.setExclusive(True)
        self._sh_filter_btns: dict[str, QPushButton] = {}
        for key, label in [
            ("open", "Open / Pending"),
            ("live", "Live Cases"),
            ("mine", "My Cases"),
            ("alerts", "Sheet Alerts"),
            ("all", "All Rows"),
        ]:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setProperty("chip", True)
            if key == self._sheet_filter:
                b.setChecked(True)
            b.clicked.connect(lambda checked, k=key: self._set_sheet_filter(k))
            self._sh_filter_group.addButton(b)
            self._sh_filter_btns[key] = b
            fbar.addWidget(b)

        self.sheet_search = QLineEdit()
        self.sheet_search.setClearButtonEnabled(True)
        self.sheet_search.setPlaceholderText("Search sheet history (Ticket, Operator, Member, Issue)...")
        self.sheet_search.textChanged.connect(self._render_sheet_table)
        fbar.addWidget(self.sheet_search, 1)
        layout.addLayout(fbar)

        # Read-Only Sheet Table (7 balanced columns so Issue Summary always has room)
        self.sheet_table = QTableWidget(0, 7)
        self.sheet_table.setHorizontalHeaderLabels(
            ["Row", "State", "Ticket ID", "Operator", "Issue Summary", "Situation / Alert", "Load"]
        )
        self.sheet_table.verticalHeader().setVisible(False)
        self.sheet_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sheet_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sheet_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sheet_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sheet_table.itemSelectionChanged.connect(self._on_sheet_row_selected)

        sh = self.sheet_table.horizontalHeader()
        sh.setMinimumSectionSize(36)
        sh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(0, 48)
        sh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(1, 96)
        sh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(2, 118)
        sh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(3, 90)
        sh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        sh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(5, 162)
        sh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(6, 70)
        layout.addWidget(self.sheet_table, 1)

        footer_note = QLabel(
            "READ-ONLY MIRROR: Clicking 'Load' copies the row into Quick Case so you can draft an update or reply without altering the source file."
        )
        footer_note.setProperty("role", "hint")
        layout.addWidget(footer_note)
        return panel

    # ── Source Switching & Snapshot Updates ────────────────────────────────

    def _switch_source(self, mode: str) -> None:
        changed = self._source_mode != mode
        self._source_mode = mode
        self.left_stack.setCurrentIndex(0 if mode == "local" else 1)
        if changed and self._ui_ready:
            cur = self.left_stack.currentWidget()
            if cur is not None:
                animate_fade_in(cur, duration_ms=130, start_opacity=0.65)
        if self._composer_mode == "escalation":
            self.refresh_composer()

    def set_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self._watch_dir = Path(settings.sheet_watch_dir or str(DEFAULT_WATCH_DIR))
        self.shift_info_badge.setText(
            f"Shift: {current_shift_date_str()} ({settings.default_shift})"
        )
        self._render_sheet_table()

    def set_sheet_snapshot(self, snapshot: SheetSnapshot) -> None:
        self._sheet_snapshot = snapshot
        total = len(snapshot.rows)
        open_live_cnt = sum(1 for r in snapshot.open_rows() if r.case.case_type == "Live")
        live_cnt = sum(1 for r in snapshot.rows if r.case.case_type == "Live")
        my_name = (self.settings.team_member or "").strip().lower()
        mine_cnt = sum(1 for r in snapshot.rows if r.case.team_member.strip().lower() == my_name)
        alert_cnt = sum(1 for r in snapshot.rows if r.has_sheet_alert())

        if snapshot.error:
            self.sheet_status_lbl.setText(f"Sync Error: {snapshot.error}")
            self.btn_src_sheet.setText("Live Sheet View (Error)")
        elif total == 0:
            self.sheet_status_lbl.setText(
                f"Read-Only Watch: {self._watch_dir} — Drop a Backlog Cases .xlsx or .csv file here to sync automatically."
            )
            self.btn_src_sheet.setText("Live Sheet View (Empty)")
        else:
            self.sheet_status_lbl.setText(
                f"Synced (Read-Only): {snapshot.source_label}  |  {total} rows ({open_live_cnt} live open)  |  Updated {snapshot.loaded_at}"
            )
            self.btn_src_sheet.setText(f"Live Sheet View ({open_live_cnt} open)")

        self._sh_filter_btns["open"].setText(f"Open Live ({open_live_cnt})")
        self._sh_filter_btns["live"].setText(f"Live ({live_cnt})")
        self._sh_filter_btns["mine"].setText(f"Mine ({mine_cnt})")
        self._sh_filter_btns["alerts"].setText(f"Alerts ({alert_cnt})")
        self._sh_filter_btns["all"].setText(f"All ({total})")

        self._render_sheet_table()
        self.refresh_composer()
        if self._ui_ready and total > 0:
            pulse_widget(
                self.sheet_status_bar,
                "error" if snapshot.error else "ok",
                self._theme,
                duration_ms=420,
                radius=6.0,
            )

    def _apply_static_theme_styles(self) -> None:
        t = get_tokens(self._theme)
        self.shift_info_badge.setStyleSheet(
            f"border: 1px solid {t['border']}; border-radius: 5px; padding: 3px 8px; "
            f"font-size: 11px; color: {t['muted']}; background-color: {t['panel']};"
        )
        set_button_base_icon(self.copy_composer_btn, make_icon("copy", t["accent_ink"], 14))
        set_button_base_icon(self.reset_composer_btn, make_icon("refresh", t["ink"], 13))

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self._apply_static_theme_styles()
        self._render_table()
        self._render_sheet_table()

    def reload(self) -> None:
        self._cases = self.db.list_cases()
        today = current_shift_date_str()
        today_cases = [c for c in self._cases if c.shift_date == today]
        open_cases = [c for c in self._cases if c.case_state in {"Open", "In Progress", "Pending"}]
        closed_today = [c for c in today_cases if c.case_state == "Closed"]

        self._filter_btns["all_today"].setText(f"All Today ({len(today_cases)})")
        self._filter_btns["open"].setText(f"Open / Pending ({len(open_cases)})")
        self._filter_btns["closed"].setText(f"Closed ({len(closed_today)})")
        self._filter_btns["history"].setText(f"Full History ({len(self._cases)})")

        self._render_table()
        self.refresh_composer()

    # ── Local Queue Filtering & Rendering ──────────────────────────────────

    def _set_filter(self, mode: str) -> None:
        self._filter_mode = mode
        self._render_table()

    def _filtered_cases(self) -> list[CaseRecord]:
        today = current_shift_date_str()
        q = self.search_input.text().strip().lower()
        out: list[CaseRecord] = []
        for c in self._cases:
            if self._filter_mode == "all_today" and c.shift_date != today:
                continue
            elif self._filter_mode == "open" and c.case_state not in {"Open", "In Progress", "Pending"}:
                continue
            elif self._filter_mode == "closed" and not (c.shift_date == today and c.case_state == "Closed"):
                continue
            if q:
                hay = f"{c.ticket_id} {c.operator_name} {c.issue_summary} {c.current_situation} {c.player_id} {c.round_id}".lower()
                if q not in hay:
                    continue
            out.append(c)
        return out

    def _make_state_widget(self, state: str) -> QWidget:
        t = get_tokens(self._theme)
        st_lbl = QLabel(state)
        st_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if state == "Closed":
            fg, bg, bd = t["accent"], t["accent_tint"], t["accent_border"]
        elif state in ("Pending", "In Progress"):
            fg, bg, bd = t["amber"], t["amber_bg"], t["amber_border"]
        else:
            fg, bg, bd = t["sky"], t["sky_bg"], t["sky_border"]
        st_lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 4px; padding: 2px 5px; font-size: 10.5px; font-weight: 600;"
        )
        wrap = QWidget()
        wrap.setProperty("transparent", True)
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(4, 4, 4, 4)
        wl.addWidget(st_lbl)
        return wrap

    def _render_table(self) -> None:
        rows = self._filtered_cases()
        self.table.setRowCount(0)
        self._row_checks.clear()

        for row_idx, c in enumerate(rows):
            self.table.insertRow(row_idx)
            self.table.setRowHeight(row_idx, 42)

            cb_wrap = QWidget()
            cb_wrap.setProperty("transparent", True)
            cb_l = QHBoxLayout(cb_wrap)
            cb_l.setContentsMargins(0, 0, 0, 0)
            cb_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.toggled.connect(self._update_selected_count)
            cb_l.addWidget(cb)
            self.table.setCellWidget(row_idx, 0, cb_wrap)
            self._row_checks.append((cb, c))

            self.table.setCellWidget(row_idx, 1, self._make_state_widget(c.case_state))

            it_ticket = QTableWidgetItem(c.ticket_id or f"#{c.id}")
            it_ticket.setData(Qt.ItemDataRole.UserRole, c.id)
            self.table.setItem(row_idx, 2, it_ticket)
            self.table.setItem(row_idx, 3, QTableWidgetItem(c.operator_name))
            self.table.setItem(row_idx, 4, QTableWidgetItem(c.issue_summary))
            self.table.setItem(row_idx, 5, QTableWidgetItem(c.current_situation))

            act_w = QWidget()
            act_w.setProperty("transparent", True)
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(2, 4, 2, 4)
            act_l.setSpacing(3)

            edit_b = QPushButton("Edit")
            edit_b.setProperty("chip", True)
            edit_b.setFixedHeight(25)
            edit_b.setStyleSheet("padding: 2px 7px; font-size: 11px;")
            edit_b.clicked.connect(lambda checked, cid=c.id: self._emit_edit(cid))
            act_l.addWidget(edit_b)

            ap_b = QPushButton("A-P")
            ap_b.setProperty("chip", True)
            ap_b.setFixedHeight(25)
            ap_b.setStyleSheet("padding: 2px 6px; font-size: 11px;")
            ap_b.setToolTip("Copy Excel row A-P")
            ap_b.clicked.connect(lambda checked, rec=c, b=ap_b: self._copy_single_main(rec, b))
            act_l.addWidget(ap_b)

            if c.is_open_live():
                fu_b = QPushButton("AS")
                fu_b.setProperty("variant", "amber")
                fu_b.setFixedHeight(25)
                fu_b.setStyleSheet("padding: 2px 6px; font-size: 11px;")
                fu_b.setToolTip("Copy Follow-up columns AS-AZ")
                fu_b.clicked.connect(lambda checked, rec=c, b=fu_b: self._copy_single_fu(rec, b))
                act_l.addWidget(fu_b)

            del_b = QPushButton("x")
            del_b.setProperty("variant", "ghost")
            del_b.setFixedSize(20, 25)
            del_b.setStyleSheet("padding: 0px; font-size: 11px;")
            del_b.setToolTip("Delete case from local history")
            del_b.clicked.connect(lambda checked, cid=c.id: self._delete_case(cid))
            act_l.addWidget(del_b)
            act_l.addStretch()

            self.table.setCellWidget(row_idx, 6, act_w)

        self._update_selected_count()

    # ── Read-Only Live Sheet Filtering & Rendering ─────────────────────────

    def _set_sheet_filter(self, key: str) -> None:
        self._sheet_filter = key
        self._render_sheet_table()

    def _filtered_sheet_rows(self) -> list[SheetCaseRow]:
        q = self.sheet_search.text().strip().lower()
        my_name = (self.settings.team_member or "").strip().lower()
        out: list[SheetCaseRow] = []
        for sr in self._sheet_snapshot.rows:
            c = sr.case
            if self._sheet_filter == "open" and not (
                c.case_type == "Live" and c.case_state in {"Open", "In Progress", "Pending"}
            ):
                continue
            elif self._sheet_filter == "live" and c.case_type != "Live":
                continue
            elif self._sheet_filter == "mine" and c.team_member.strip().lower() != my_name:
                continue
            elif self._sheet_filter == "alerts" and not sr.has_sheet_alert():
                continue

            if q:
                hay = (
                    f"{sr.excel_row_number} {c.ticket_id} {c.operator_name} {c.team_member} "
                    f"{c.issue_summary} {c.reasoning} {c.current_situation} {sr.followup_check}"
                ).lower()
                if q not in hay:
                    continue
            out.append(sr)
        return out

    def _render_sheet_table(self) -> None:
        rows = self._filtered_sheet_rows()
        self.sheet_table.setRowCount(0)

        for idx, sr in enumerate(rows):
            c = sr.case
            self.sheet_table.insertRow(idx)
            self.sheet_table.setRowHeight(idx, 40)

            row_it = QTableWidgetItem(str(sr.excel_row_number))
            row_it.setData(Qt.ItemDataRole.UserRole, sr)
            row_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.sheet_table.setItem(idx, 0, row_it)

            self.sheet_table.setCellWidget(idx, 1, self._make_state_widget(c.case_state))

            tick_it = QTableWidgetItem(c.ticket_id)
            tick_it.setToolTip(f"Team member: {c.team_member}\nShift: {c.shift_date} ({c.shift})")
            self.sheet_table.setItem(idx, 2, tick_it)
            self.sheet_table.setItem(idx, 3, QTableWidgetItem(c.operator_name))
            self.sheet_table.setItem(idx, 4, QTableWidgetItem(c.issue_summary))

            sit_text = c.current_situation
            if sr.followup_check and sr.followup_check.lower() != "ok":
                sit_text = f"[!] {sr.followup_check}"
            sit_item = QTableWidgetItem(sit_text)
            sit_item.setToolTip(
                f"Member: {c.team_member}\n"
                f"Situation: {c.current_situation}\n"
                f"Follow-up check: {sr.followup_check or 'N/A'}\n"
                f"Next action: {c.next_action or 'N/A'}"
            )
            self.sheet_table.setItem(idx, 5, sit_item)

            act_w = QWidget()
            act_w.setProperty("transparent", True)
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 4, 4, 4)
            act_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            load_btn = QPushButton("Load")
            load_btn.setProperty("chip", True)
            load_btn.setFixedHeight(25)
            load_btn.setStyleSheet("padding: 2px 6px; font-size: 11px;")
            load_btn.setToolTip("Load this spreadsheet row into Quick Case to update/reply")
            load_btn.clicked.connect(lambda checked, row_obj=sr: self.loadSheetRowRequested.emit(row_obj))
            act_l.addWidget(load_btn)
            self.sheet_table.setCellWidget(idx, 6, act_w)

    def _open_watch_folder(self) -> None:
        self._watch_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._watch_dir.resolve())))
        flash_button_confirm(self.open_dir_btn, "Opened", kind="ok", duration_ms=950, theme=self._theme)

    def _on_reload_sheet_clicked(self) -> None:
        flash_button_confirm(self.reload_sheet_btn, "Reloaded", kind="ok", duration_ms=950, theme=self._theme)
        self.reloadSheetRequested.emit()

    def _trigger_clipboard_sync(self) -> None:
        cb = QGuiApplication.clipboard()
        text = cb.text() if cb is not None else ""
        flash_button_confirm(self.paste_sync_btn, "Synced", kind="ok", duration_ms=1000, theme=self._theme)
        self.syncClipboardRequested.emit(text)

    # ── Batch Selection & Local Actions ────────────────────────────────────

    def _selected_checked_cases(self) -> list[CaseRecord]:
        return [c for cb, c in self._row_checks if cb.isChecked()]

    def _update_selected_count(self) -> None:
        sel = self._selected_checked_cases()
        n = len(sel)
        total = len(self._row_checks)
        self.selected_count_lbl.setText(f"{n} row(s) selected")
        self.select_all_btn.setText("Clear Selection" if (total > 0 and n == total) else "Select All")
        self.batch_copy_main_btn.setEnabled(n > 0)
        self.batch_copy_fu_btn.setEnabled(n > 0)
        set_button_base_text(
            self.batch_copy_main_btn, f"Copy {n} Row(s) (A-P)" if n else "Copy Selected (A-P)"
        )
        set_button_base_text(
            self.batch_copy_fu_btn,
            f"Copy {n} Follow-up(s) (AS-AZ)" if n else "Copy Selected Follow-ups (AS-AZ)",
        )

    def _toggle_select_all(self) -> None:
        if not self._row_checks:
            return
        all_checked = all(cb.isChecked() for cb, _ in self._row_checks)
        for cb, _ in self._row_checks:
            cb.setChecked(not all_checked)
        pulse_widget(self.selected_count_lbl, "info", self._theme, duration_ms=340, radius=4.0)

    def _emit_edit(self, case_id: int | None) -> None:
        if case_id is not None:
            self.editCaseRequested.emit(case_id)

    def _copy_single_main(self, rec: CaseRecord, btn: QPushButton | None = None) -> None:
        rows = build_excel_main_rows([rec], include_optional=self.settings.include_optional_on_copy)
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        if btn is not None:
            flash_button_confirm(btn, "OK", kind="ok", duration_ms=1000, theme=self._theme)
        self.toastRequested.emit(f"Copied Excel row for {rec.ticket_id or f'#{rec.id}'}!", "ok")

    def _copy_single_fu(self, rec: CaseRecord, btn: QPushButton | None = None) -> None:
        rows = build_excel_followup_rows([rec])
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        if btn is not None:
            flash_button_confirm(btn, "OK", kind="ok", duration_ms=1000, theme=self._theme)
        self.toastRequested.emit(
            f"Copied Follow-up (AS-AZ) for {rec.ticket_id or f'#{rec.id}'}!", "ok"
        )

    def _batch_copy_main(self) -> None:
        sel = self._selected_checked_cases()
        if not sel:
            return
        ordered = list(reversed(sel))
        rows = build_excel_main_rows(
            ordered, include_optional=self.settings.include_optional_on_copy
        )
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        flash_button_confirm(
            self.batch_copy_main_btn,
            f"Copied {len(ordered)} Row(s)",
            kind="ok",
            duration_ms=1250,
            theme=self._theme,
        )
        self.toastRequested.emit(f"Copied {len(ordered)} row(s) (A-P) to clipboard!", "ok")

    def _batch_copy_followup(self) -> None:
        sel = self._selected_checked_cases()
        if not sel:
            return
        ordered = list(reversed(sel))
        rows = build_excel_followup_rows(ordered)
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        flash_button_confirm(
            self.batch_copy_fu_btn,
            f"Copied {len(ordered)} AS-AZ",
            kind="ok",
            duration_ms=1250,
            theme=self._theme,
        )
        self.toastRequested.emit(
            f"Copied {len(ordered)} Follow-up row(s) (AS-AZ) to clipboard!", "ok"
        )

    def _delete_case(self, case_id: int | None) -> None:
        if case_id is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Case",
            f"Remove Case #{case_id} from local Shift Queue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.db.delete_case(case_id)
            self.reload()
            self.queueChanged.emit()
            self.toastRequested.emit(f"Deleted Case #{case_id}.", "warn")

    def _export_csv(self) -> None:
        cases = self._filtered_cases()
        if not cases:
            self.toastRequested.emit("No cases in current view to export.", "warn")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Shift Backup CSV", "gv_shift_backup.csv", "CSV Files (*.csv)"
        )
        if not path:
            return
        csv_text = export_cases_to_csv(list(reversed(cases)))
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(csv_text)
        self.toastRequested.emit(f"Exported {len(cases)} case(s) to CSV.", "ok")

    # ── Composer (Handover / Escalation) ──

    def _set_composer_mode(self, mode: str) -> None:
        self._composer_mode = mode
        if mode == "handover":
            self.include_sheet_in_handover_chk.show()
            self.composer_hint.setText(
                "Auto-built from today's local shift cases + open cases in Live Sheet."
            )
            set_button_base_text(self.copy_composer_btn, "Copy Handover for Teams")
        else:
            self.include_sheet_in_handover_chk.hide()
            self.composer_hint.setText(
                "Select any row (Local Queue or Live Sheet) to generate its Escalation block (Template 3)."
            )
            set_button_base_text(self.copy_composer_btn, "Copy Escalation for Teams")
        self.refresh_composer()
        if self._ui_ready:
            pulse_widget(self.composer_edit, "info", self._theme, duration_ms=340, radius=6.0)

    def _on_refresh_composer_clicked(self) -> None:
        self.refresh_composer()
        flash_button_confirm(
            self.reset_composer_btn, "Refreshed", kind="ok", duration_ms=1000, theme=self._theme
        )
        pulse_widget(self.composer_edit, "ok", self._theme, duration_ms=380, radius=6.0)

    def _on_row_selected(self) -> None:
        if self._composer_mode == "escalation" and self._source_mode == "local":
            self.refresh_composer()

    def _on_sheet_row_selected(self) -> None:
        if self._composer_mode == "escalation" and self._source_mode == "sheet":
            self.refresh_composer()

    def refresh_composer(self) -> None:
        if self._composer_mode == "handover":
            today = current_shift_date_str()
            relevant: list[CaseRecord] = [
                c
                for c in self._cases
                if c.shift_date == today or c.case_state in {"Open", "In Progress", "Pending"}
            ]
            if self.include_sheet_in_handover_chk.isChecked() and self._sheet_snapshot.rows:
                seen_keys = {
                    (c.ticket_id.strip().lower(), c.issue_summary.strip().lower())
                    for c in relevant
                }
                for sr in self._sheet_snapshot.open_rows():
                    c = sr.case
                    if c.case_type != "Live":
                        continue
                    key = (c.ticket_id.strip().lower(), c.issue_summary.strip().lower())
                    if key not in seen_keys:
                        seen_keys.add(key)
                        relevant.append(c)
            self.composer_edit.setPlainText(generate_shift_handover(relevant))
        else:
            target_case: CaseRecord | None = None
            if self._source_mode == "sheet":
                row = self.sheet_table.currentRow()
                if row >= 0:
                    it = self.sheet_table.item(row, 0)
                    sr = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
                    if isinstance(sr, SheetCaseRow):
                        target_case = sr.case
            else:
                row = self.table.currentRow()
                if row >= 0:
                    it = self.table.item(row, 2)
                    if it is not None:
                        cid = it.data(Qt.ItemDataRole.UserRole)
                        target_case = next((c for c in self._cases if c.id == cid), None)

            if target_case is None and self._cases:
                target_case = self._cases[0]
            if target_case is None and self._sheet_snapshot.rows:
                target_case = self._sheet_snapshot.rows[0].case

            if target_case is not None:
                self.composer_edit.setPlainText(generate_escalation_template(target_case))
            else:
                self.composer_edit.setPlainText(
                    "Save a case or load a spreadsheet to auto-populate Escalation Template 3."
                )

    def _copy_composer(self) -> None:
        text = self.composer_edit.toPlainText().strip()
        if not text:
            return
        copy_plain_text(text)
        label = "Shift Handover" if self._composer_mode == "handover" else "Escalation Template"
        flash_button_confirm(
            self.copy_composer_btn,
            "Copied for Teams",
            kind="ok",
            duration_ms=1300,
            theme=self._theme,
        )
        pulse_widget(self.composer_edit, "ok", self._theme, duration_ms=420, radius=6.0)
        self.toastRequested.emit(f"Copied {label} for Teams!", "ok")
