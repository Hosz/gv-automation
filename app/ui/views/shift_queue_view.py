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

from app.config import DEFAULT_WATCH_DIR, EXCEL_ONLINE_UI_ENABLED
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
from app.ui.widgets.flow_layout import (
    FlowLayout,
    SplitFlowLayout,
    make_flow_group,
    make_inline_group,
)
from app.ui.widgets.ticket_detail_widget import TicketDetailDialog, TicketDetailPanel


class ShiftQueueView(QWidget):
    """Local Shift Queue + Read-Only Live Sheet View (Watch Folder) + Handover & Escalation composer."""

    editCaseRequested = Signal(int)
    loadSheetRowRequested = Signal(object)  # emits SheetCaseRow
    reloadSheetRequested = Signal()
    syncClipboardRequested = Signal(str, str)  # (tsv_text, html_text)
    excelSyncOrConnectRequested = Signal()
    aiLearnRequested = Signal()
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
        self._composer_mode = "handover"  # handover | escalation | details
        self._cases: list[CaseRecord] = []
        self._row_checks: list[tuple[QCheckBox, CaseRecord]] = []
        self._sheet_snapshot = SheetSnapshot()
        self._watch_dir: Path = Path(settings.sheet_watch_dir or str(DEFAULT_WATCH_DIR))
        self._last_split_orient: Qt.Orientation | None = None
        self._ui_ready = False
        self.setMinimumWidth(0)

        self._build_ui()
        self._apply_static_theme_styles()
        self.reload()
        self._ui_ready = True

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header Row with Source Mode Switcher (title+shift left, source tabs right — wraps intact when narrow)
        hdr = SplitFlowLayout(margin=0, h_spacing=12, v_spacing=6)
        title = QLabel("Shift Queue & Handover")
        title.setProperty("role", "pageTitle")

        self.shift_info_badge = QLabel(
            f"Shift: {current_shift_date_str()} ({self.settings.default_shift})"
        )
        self.shift_info_badge.setProperty("mono", True)
        hdr_left = make_flow_group(title, self.shift_info_badge, h_spacing=8, v_spacing=4)

        # Source toggle (kept together as one segmented tab group)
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
        hdr_right = make_flow_group(self.btn_src_local, self.btn_src_sheet, h_spacing=6, v_spacing=4)
        hdr.addWidget(hdr_left)
        hdr.addWidget(hdr_right)
        root.addLayout(hdr)

        # Adaptive Two-Pane Workspace (Horizontal when wide, Vertical when compact split-screen)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(4)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

        # ── Left Pane Stack ──
        self.left_stack = QStackedWidget()
        self.left_stack.setMinimumWidth(0)
        self.left_stack.addWidget(self._build_local_queue_pane())
        self.left_stack.addWidget(self._build_sheet_view_pane())
        self.splitter.addWidget(self.left_stack)

        # ── Right Pane: Handover / Escalation Composer + Ticket Details Inspector ──
        right = QFrame()
        right.setProperty("panel", True)
        right.setMinimumWidth(0)
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(10, 10, 10, 10)
        right_l.setSpacing(8)

        mode_row = FlowLayout(margin=0, h_spacing=5, v_spacing=5, fill_single_row=True)
        self._comp_group = QButtonGroup(self)
        self._comp_group.setExclusive(True)
        self.btn_handover_tab = QPushButton("Handover")
        self.btn_handover_tab.setCheckable(True)
        self.btn_handover_tab.setChecked(True)
        self.btn_handover_tab.setProperty("chip", True)
        self.btn_handover_tab.setToolTip("Shift Handover (Template 4)")
        self.btn_handover_tab.clicked.connect(lambda: self._set_composer_mode("handover"))

        self.btn_esc_tab = QPushButton("Escalation")
        self.btn_esc_tab.setCheckable(True)
        self.btn_esc_tab.setProperty("chip", True)
        self.btn_esc_tab.setToolTip("Escalation (Template 3)")
        self.btn_esc_tab.clicked.connect(lambda: self._set_composer_mode("escalation"))

        self.btn_details_tab = QPushButton("Ticket Details")
        self.btn_details_tab.setCheckable(True)
        self.btn_details_tab.setProperty("chip", True)
        self.btn_details_tab.setToolTip("Complete details of the selected ticket")
        self.btn_details_tab.clicked.connect(lambda: self._set_composer_mode("details"))

        self._comp_group.addButton(self.btn_handover_tab)
        self._comp_group.addButton(self.btn_esc_tab)
        self._comp_group.addButton(self.btn_details_tab)
        mode_row.addWidget(self.btn_handover_tab)
        mode_row.addWidget(self.btn_esc_tab)
        mode_row.addWidget(self.btn_details_tab)
        right_l.addLayout(mode_row)

        self.right_stack = QStackedWidget()
        self.right_stack.setMinimumWidth(0)

        # Page 0: Handover & Escalation Composer
        composer_page = QWidget()
        composer_page.setProperty("transparent", True)
        composer_page.setMinimumWidth(0)
        cp_l = QVBoxLayout(composer_page)
        cp_l.setContentsMargins(0, 0, 0, 0)
        cp_l.setSpacing(8)

        self.include_sheet_in_handover_chk = QCheckBox(
            "Include Open/Pending Live Sheet cases"
        )
        self.include_sheet_in_handover_chk.setChecked(True)
        self.include_sheet_in_handover_chk.setMinimumWidth(0)
        self.include_sheet_in_handover_chk.toggled.connect(self.refresh_composer)
        cp_l.addWidget(self.include_sheet_in_handover_chk)

        self.composer_hint = QLabel(
            "Auto-built from today's local shift cases + open cases in Live Sheet."
        )
        self.composer_hint.setProperty("role", "hint")
        self.composer_hint.setWordWrap(True)
        self.composer_hint.setMinimumWidth(0)
        cp_l.addWidget(self.composer_hint)

        self.composer_edit = QPlainTextEdit()
        self.composer_edit.setProperty("mono", True)
        self.composer_edit.setMinimumWidth(0)
        cp_l.addWidget(self.composer_edit, 1)

        comp_btns = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        self.reset_composer_btn = QPushButton("Refresh")
        self.reset_composer_btn.setMinimumHeight(32)
        self.reset_composer_btn.clicked.connect(self._on_refresh_composer_clicked)
        self.copy_composer_btn = QPushButton("Copy Handover for Teams")
        self.copy_composer_btn.setProperty("variant", "primary")
        self.copy_composer_btn.setMinimumHeight(32)
        self.copy_composer_btn.clicked.connect(self._copy_composer)
        comp_btns.addWidget(self.reset_composer_btn)
        comp_btns.addWidget(self.copy_composer_btn)
        cp_l.addLayout(comp_btns)
        self.right_stack.addWidget(composer_page)

        # Page 1: Full Ticket Details Inspector
        self.detail_panel = TicketDetailPanel(theme=self._theme, show_expand_btn=True, parent=self)
        self.detail_panel.loadToQuickCaseRequested.connect(self._load_inspected_ticket)
        self.detail_panel.copyExcelMainRequested.connect(self._copy_inspected_main)
        self.detail_panel.copyExcelFollowupRequested.connect(self._copy_inspected_followup)
        self.detail_panel.expandRequested.connect(self._open_inspected_dialog)
        self.detail_panel.toastRequested.connect(self.toastRequested.emit)
        self.right_stack.addWidget(self.detail_panel)

        right_l.addWidget(self.right_stack, 1)

        self.splitter.addWidget(right)
        self.splitter.setSizes([760, 380])
        self.splitter.splitterMoved.connect(lambda *_: self._update_table_column_modes())

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if not hasattr(self, "splitter"):
            return
        w = self.width()
        target = Qt.Orientation.Horizontal if w >= 940 else Qt.Orientation.Vertical
        if target != self._last_split_orient:
            self._last_split_orient = target
            self.splitter.setOrientation(target)
            if target == Qt.Orientation.Horizontal:
                self.splitter.setSizes([int(w * 0.62), max(330, int(w * 0.38))])
            else:
                h = max(400, self.height())
                self.splitter.setSizes([int(h * 0.54), int(h * 0.46)])
        self._update_table_column_modes()

    def _update_table_column_modes(self) -> None:
        """Prevent 'Issue Summary' from crushing below readable width; fall back to clean horizontal scroll."""
        if hasattr(self, "table"):
            hh = self.table.horizontalHeader()
            vw = self.table.viewport().width()
            if vw >= 720:
                if hh.sectionResizeMode(4) != QHeaderView.ResizeMode.Stretch:
                    hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
            else:
                if hh.sectionResizeMode(4) != QHeaderView.ResizeMode.Interactive:
                    hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
                    self.table.setColumnWidth(4, 180)
        if hasattr(self, "sheet_table"):
            sh = self.sheet_table.horizontalHeader()
            svw = self.sheet_table.viewport().width()
            if svw >= 660:
                if sh.sectionResizeMode(4) != QHeaderView.ResizeMode.Stretch:
                    sh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
            else:
                if sh.sectionResizeMode(4) != QHeaderView.ResizeMode.Interactive:
                    sh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
                    self.sheet_table.setColumnWidth(4, 180)

    def _build_local_queue_pane(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("panel", True)
        panel.setMinimumWidth(0)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Responsive filter chips (FlowLayout) + Search & Export row
        chips_bar = FlowLayout(margin=0, h_spacing=5, v_spacing=5)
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
            chips_bar.addWidget(b)
        layout.addLayout(chips_bar)

        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(0)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setPlaceholderText("Filter Ticket ID, Operator, Issue...")
        self.search_input.textChanged.connect(self._render_table)
        search_row.addWidget(self.search_input, 1)

        export_btn = QPushButton("Export CSV")
        export_btn.clicked.connect(self._export_csv)
        search_row.addWidget(export_btn)
        layout.addLayout(search_row)

        tbl_hdr = QHBoxLayout()
        th_l = QLabel("MY SHIFT CASES (LOCAL SQLITE — COLS A-P & AS-AZ)")
        th_l.setProperty("role", "sectionLabel")
        th_l.setMinimumWidth(0)
        tbl_hdr.addWidget(th_l, 1)
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.setProperty("chip", True)
        self.select_all_btn.clicked.connect(self._toggle_select_all)
        tbl_hdr.addWidget(self.select_all_btn)
        layout.addLayout(tbl_hdr)

        self.table = QTableWidget(0, 7)
        self.table.setMinimumWidth(0)
        self.table.setHorizontalHeaderLabels(
            ["", "State", "Ticket ID", "Operator", "Issue Summary", "Timeline (Col O)", "Actions"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.cellClicked.connect(self._on_local_cell_clicked)
        self.table.cellDoubleClicked.connect(self._on_local_cell_double_clicked)

        hh = self.table.horizontalHeader()
        hh.setMinimumSectionSize(28)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 32)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 90)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(2, 108)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(3, 84)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(5, 126)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(6, 144)
        layout.addWidget(self.table, 1)

        batch_row = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        self.selected_count_lbl = QLabel("0 row(s) selected")
        self.selected_count_lbl.setProperty("mono", True)
        self.selected_count_lbl.setProperty("role", "hint")
        batch_row.addWidget(self.selected_count_lbl)

        self.batch_copy_main_btn = QPushButton("Copy Selected (A-P)")
        self.batch_copy_main_btn.clicked.connect(self._batch_copy_main)
        self.batch_copy_fu_btn = QPushButton("Copy Selected Follow-ups (AS-AZ)")
        self.batch_copy_fu_btn.setProperty("variant", "amber")
        self.batch_copy_fu_btn.clicked.connect(self._batch_copy_followup)
        batch_row.addWidget(
            make_flow_group(self.batch_copy_main_btn, self.batch_copy_fu_btn, h_spacing=6, v_spacing=5)
        )
        layout.addLayout(batch_row)
        return panel

    def _build_sheet_view_pane(self) -> QWidget:
        panel = QFrame()
        panel.setProperty("panel", True)
        panel.setMinimumWidth(0)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Watch Folder Status Banner (2-row responsive layout: full-width status line + wrapping FlowLayout actions)
        self.sheet_status_bar = QFrame()
        self.sheet_status_bar.setObjectName("ReminderStrip")
        self.sheet_status_bar.setMinimumWidth(0)
        sb_outer = QVBoxLayout(self.sheet_status_bar)
        sb_outer.setContentsMargins(10, 8, 10, 8)
        sb_outer.setSpacing(7)

        self.sheet_status_lbl = QLabel("Watching sheet_sync/ — drop Backlog Cases .xlsx or .csv here")
        self.sheet_status_lbl.setProperty("mono", True)
        self.sheet_status_lbl.setStyleSheet("font-size: 11.5px; background: transparent;")
        self.sheet_status_lbl.setWordWrap(True)
        self.sheet_status_lbl.setMinimumWidth(0)
        sb_outer.addWidget(self.sheet_status_lbl)

        sb_actions = FlowLayout(margin=0, h_spacing=6, v_spacing=5)

        self.open_dir_btn = QPushButton(" Open Folder")
        self.open_dir_btn.setProperty("chip", True)
        self.open_dir_btn.setFixedHeight(28)
        self.open_dir_btn.setToolTip("Open the watched sheet_sync folder in your file manager")
        self.open_dir_btn.clicked.connect(self._open_watch_folder)

        self.reload_sheet_btn = QPushButton(" Reload")
        self.reload_sheet_btn.setProperty("chip", True)
        self.reload_sheet_btn.setFixedHeight(28)
        self.reload_sheet_btn.clicked.connect(self._on_reload_sheet_clicked)

        self.paste_sync_btn = QPushButton(" Sync Clipboard")
        self.paste_sync_btn.setProperty("chip", True)
        self.paste_sync_btn.setFixedHeight(28)
        self.paste_sync_btn.setToolTip("Parse rows copied directly (Ctrl+C) from Excel Online")
        self.paste_sync_btn.clicked.connect(self._trigger_clipboard_sync)

        self.excel_live_btn = QPushButton(" Connect Excel")
        self.excel_live_btn.setProperty("chip", True)
        self.excel_live_btn.setFixedHeight(28)
        self.excel_live_btn.setToolTip(
            "Connect Microsoft 365 account for automatic read-only Excel Online live sync"
        )
        self.excel_live_btn.clicked.connect(self.excelSyncOrConnectRequested.emit)
        self.excel_live_btn.setVisible(EXCEL_ONLINE_UI_ENABLED)

        self.ai_learn_btn = QPushButton(" AI Learn")
        self.ai_learn_btn.setProperty("variant", "primary")
        self.ai_learn_btn.setFixedHeight(28)
        self.ai_learn_btn.setStyleSheet("padding: 2px 11px; font-size: 12px;")
        self.ai_learn_btn.setToolTip(
            "Analyze synced Backlog Cases & reviewer notes with AI to suggest new scenarios, QA rules & lookups (Ctrl+Shift+L)"
        )
        self.ai_learn_btn.clicked.connect(self.aiLearnRequested.emit)

        sb_actions.addWidget(self.open_dir_btn)
        sb_actions.addWidget(self.reload_sheet_btn)
        sb_actions.addWidget(self.paste_sync_btn)
        sb_actions.addWidget(self.excel_live_btn)
        sb_actions.addWidget(self.ai_learn_btn)
        sb_outer.addLayout(sb_actions)
        layout.addWidget(self.sheet_status_bar)

        # Sheet Filter Chips (FlowLayout) + Search Bar
        sh_chips = FlowLayout(margin=0, h_spacing=5, v_spacing=5)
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
            sh_chips.addWidget(b)
        layout.addLayout(sh_chips)

        self.sheet_search = QLineEdit()
        self.sheet_search.setMinimumWidth(0)
        self.sheet_search.setClearButtonEnabled(True)
        self.sheet_search.setPlaceholderText("Search sheet history (Ticket, Operator, Member, Issue)...")
        self.sheet_search.textChanged.connect(self._render_sheet_table)
        layout.addWidget(self.sheet_search)

        # Read-Only Sheet Table (7 balanced columns so Issue Summary always has room)
        self.sheet_table = QTableWidget(0, 7)
        self.sheet_table.setMinimumWidth(0)
        self.sheet_table.setHorizontalHeaderLabels(
            ["Row", "State", "Ticket ID", "Operator", "Issue Summary", "Situation / Alert", "Load"]
        )
        self.sheet_table.verticalHeader().setVisible(False)
        self.sheet_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sheet_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sheet_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sheet_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.sheet_table.itemSelectionChanged.connect(self._on_sheet_row_selected)
        self.sheet_table.cellClicked.connect(self._on_sheet_cell_clicked)
        self.sheet_table.cellDoubleClicked.connect(self._on_sheet_cell_double_clicked)

        sh = self.sheet_table.horizontalHeader()
        sh.setMinimumSectionSize(36)
        sh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(0, 52)
        sh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(1, 88)
        sh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(2, 104)
        sh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(3, 82)
        sh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        sh.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.sheet_table.setColumnWidth(5, 140)
        sh.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)
        self.sheet_table.setColumnWidth(6, 62)
        layout.addWidget(self.sheet_table, 1)

        footer_note = QLabel(
            "READ-ONLY MIRROR: Clicking 'Load' copies the row into Quick Case so you can draft an update or reply without altering the source file."
        )
        footer_note.setProperty("role", "hint")
        footer_note.setWordWrap(True)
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

    def set_excel_live_state(
        self,
        connected: bool,
        account_email: str = "",
        *,
        polling_sec: int | None = None,
        syncing: bool = False,
    ) -> None:
        t = get_tokens(self._theme)
        if syncing:
            lbl = "Syncing Excel..."
            tip = f"Pulling latest read-only rows from Excel Online ({account_email})..."
            icon_col = t["accent"]
        elif connected:
            lbl = f"Excel Live ({polling_sec}s)" if polling_sec else "Sync Excel"
            tip = (
                f"Connected as {account_email}. Click to pull latest Backlog Cases rows from Excel Online right now."
            )
            icon_col = t["accent"]
        else:
            lbl = "Connect Excel"
            tip = "Sign in to Microsoft 365 (read-only Graph API) for live Excel Online sync"
            icon_col = t["muted"]
        set_button_base_text(self.excel_live_btn, lbl)
        set_button_base_icon(self.excel_live_btn, make_icon("cloud", icon_col, 13))
        self.excel_live_btn.setText(lbl)
        self.excel_live_btn.setToolTip(tip)
        self.excel_live_btn.setEnabled(not syncing)
        self.excel_live_btn.setVisible(EXCEL_ONLINE_UI_ENABLED)

    def set_knowledge_badge(self, total_indexed: int, unanalyzed: int) -> None:
        if unanalyzed > 0:
            label = f" AI Learn ({unanalyzed} new)"
        elif total_indexed > 0:
            label = " AI Learn"
        else:
            label = " AI Learn"
        set_button_base_text(self.ai_learn_btn, label)
        self.ai_learn_btn.setText(label)
        self.ai_learn_btn.setEnabled(total_indexed > 0)

    def _apply_static_theme_styles(self) -> None:
        t = get_tokens(self._theme)
        self.shift_info_badge.setStyleSheet(
            f"border: 1px solid {t['border']}; border-radius: 5px; padding: 3px 8px; "
            f"font-size: 11px; color: {t['muted']}; background-color: {t['panel']};"
        )
        set_button_base_icon(self.copy_composer_btn, make_icon("copy", t["accent_ink"], 14))
        set_button_base_icon(self.reset_composer_btn, make_icon("refresh", t["ink"], 13))
        set_button_base_icon(self.open_dir_btn, make_icon("folder", t["muted"], 13))
        set_button_base_icon(self.reload_sheet_btn, make_icon("refresh", t["muted"], 13))
        set_button_base_icon(self.paste_sync_btn, make_icon("clipboard", t["muted"], 13))
        set_button_base_icon(self.excel_live_btn, make_icon("cloud", t["muted"], 13))
        set_button_base_icon(self.ai_learn_btn, make_icon("spark", t["accent_ink"], 13))

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self._apply_static_theme_styles()
        self.detail_panel.apply_theme(mode)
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
        md = cb.mimeData() if cb is not None else None
        html_text = md.html() if (md is not None and md.hasHtml()) else ""
        flash_button_confirm(self.paste_sync_btn, "Synced", kind="ok", duration_ms=1000, theme=self._theme)
        self.syncClipboardRequested.emit(text, html_text)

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

    # ── Composer (Handover / Escalation) & Ticket Details Inspector ──

    def _set_composer_mode(self, mode: str) -> None:
        prev = self._composer_mode
        self._composer_mode = mode
        if mode == "details":
            self.btn_details_tab.setChecked(True)
            self.right_stack.setCurrentIndex(1)
            if self._ui_ready and prev != mode:
                animate_fade_in(self.detail_panel, duration_ms=125, start_opacity=0.68)
            return

        self.right_stack.setCurrentIndex(0)
        if mode == "handover":
            self.btn_handover_tab.setChecked(True)
            self.include_sheet_in_handover_chk.show()
            self.composer_hint.setText(
                "Auto-built from today's local shift cases + open cases in Live Sheet."
            )
            set_button_base_text(self.copy_composer_btn, "Copy Handover for Teams")
        else:
            self.btn_esc_tab.setChecked(True)
            self.include_sheet_in_handover_chk.hide()
            self.composer_hint.setText(
                "Select any row (Local Queue or Live Sheet) to generate its Escalation block (Template 3)."
            )
            set_button_base_text(self.copy_composer_btn, "Copy Escalation for Teams")
        self.refresh_composer()
        if self._ui_ready:
            pulse_widget(self.composer_edit, "info", self._theme, duration_ms=340, radius=6.0)

    def _case_for_local_row(self, row: int) -> CaseRecord | None:
        if row < 0:
            return None
        it = self.table.item(row, 2)
        if it is None:
            return None
        cid = it.data(Qt.ItemDataRole.UserRole)
        return next((c for c in self._cases if c.id == cid), None)

    def _sheet_row_for_index(self, row: int) -> SheetCaseRow | None:
        if row < 0:
            return None
        it = self.sheet_table.item(row, 0)
        if it is None:
            return None
        sr = it.data(Qt.ItemDataRole.UserRole)
        return sr if isinstance(sr, SheetCaseRow) else None

    def _on_local_cell_clicked(self, row: int, col: int) -> None:
        if col in (0, 6):
            return
        case = self._case_for_local_row(row)
        if case is not None:
            self.detail_panel.set_local_case(case)
            self._set_composer_mode("details")

    def _on_local_cell_double_clicked(self, row: int, col: int) -> None:
        if col in (0, 6):
            return
        case = self._case_for_local_row(row)
        if case is not None:
            self.detail_panel.set_local_case(case)
            self._open_inspected_dialog()

    def _on_sheet_cell_clicked(self, row: int, col: int) -> None:
        if col == 6:
            return
        sr = self._sheet_row_for_index(row)
        if sr is not None:
            self.detail_panel.set_sheet_row(sr)
            self._set_composer_mode("details")

    def _on_sheet_cell_double_clicked(self, row: int, col: int) -> None:
        if col == 6:
            return
        sr = self._sheet_row_for_index(row)
        if sr is not None:
            self.detail_panel.set_sheet_row(sr)
            self._open_inspected_dialog()

    def _load_inspected_ticket(self) -> None:
        if self.detail_panel.current_sheet_row is not None:
            self.loadSheetRowRequested.emit(self.detail_panel.current_sheet_row)
        elif self.detail_panel.current_case is not None and self.detail_panel.current_case.id is not None:
            self.editCaseRequested.emit(self.detail_panel.current_case.id)

    def _copy_inspected_main(self) -> None:
        rec = self.detail_panel.current_case
        if rec is not None:
            self._copy_single_main(rec, self.detail_panel.btn_copy_ap)

    def _copy_inspected_followup(self) -> None:
        rec = self.detail_panel.current_case
        if rec is not None and rec.is_open_live():
            self._copy_single_fu(rec, self.detail_panel.btn_copy_fu)

    def _open_inspected_dialog(self) -> None:
        sr = self.detail_panel.current_sheet_row
        rec = self.detail_panel.current_case
        if sr is None and rec is None:
            return
        dlg = TicketDetailDialog(
            case=None if sr is not None else rec,
            sheet_row=sr,
            theme=self._theme,
            parent=self,
        )
        dlg.panel.toastRequested.connect(self.toastRequested.emit)
        dlg.exec()
        if dlg.requested_action == "load":
            self._load_inspected_ticket()
        elif dlg.requested_action == "copy_ap":
            self._copy_inspected_main()
        elif dlg.requested_action == "copy_fu":
            self._copy_inspected_followup()

    def _on_refresh_composer_clicked(self) -> None:
        self.refresh_composer()
        flash_button_confirm(
            self.reset_composer_btn, "Refreshed", kind="ok", duration_ms=1000, theme=self._theme
        )
        pulse_widget(self.composer_edit, "ok", self._theme, duration_ms=380, radius=6.0)

    def _on_row_selected(self) -> None:
        if self._source_mode != "local":
            return
        case = self._case_for_local_row(self.table.currentRow())
        if case is not None:
            self.detail_panel.set_local_case(case)
        if self._composer_mode == "escalation":
            self.refresh_composer()

    def _on_sheet_row_selected(self) -> None:
        if self._source_mode != "sheet":
            return
        sr = self._sheet_row_for_index(self.sheet_table.currentRow())
        if sr is not None:
            self.detail_panel.set_sheet_row(sr)
        if self._composer_mode == "escalation":
            self.refresh_composer()

    def refresh_composer(self) -> None:
        if self._composer_mode == "details":
            return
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
