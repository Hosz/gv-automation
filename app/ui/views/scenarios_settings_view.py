"""Tela 4 — Scenarios Manager & Settings (faithful to Stitch scenarios-settings.png)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import (
    ACTIONS_TAKEN_OPTIONS,
    APP_VERSION,
    CASE_STATES,
    DATA_DIR,
    ESCALATED_TO_OPTIONS,
    EXCEL_ONLINE_UI_ENABLED,
    EXCEL_POLL_INTERVALS,
    GITHUB_RELEASES_PAGE_URL,
    GITHUB_REPO,
    PRIORITIES,
    SHIFTS,
    SITUATION_STAGES,
    WHERE_ISSUE_SITS_OPTIONS,
    WHY_UNRESOLVED_OPTIONS,
    normalize_escalated_to,
)
from app.db.database import Database
from app.db.models import AppSettings, Scenario
from app.services.ai.cli_provider import CLIAIProvider
from app.services.app_installer import InstallStatus, get_install_status
from app.services.clipboard_excel import copy_plain_text
from app.services.sheet_learning import compute_sheet_insights
from app.services.updater import LINUX_ONE_LINE_INSTALL, WINDOWS_ONE_LINE_INSTALL, UpdateInfo
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens
from app.ui.widgets.flow_layout import (
    FlowLayout,
    SplitFlowLayout,
    make_flow_group,
    make_inline_group,
)


class ScenariosSettingsView(QWidget):
    """CRUD Scenario Editor + Operators/Providers + Profile/Clipboard + AI Connector & Feedback Loop."""

    scenariosUpdated = Signal()
    settingsUpdated = Signal(AppSettings)
    aiLearnRequested = Signal()
    checkUpdatesRequested = Signal()
    openUpdateDialogRequested = Signal(bool)  # allow_reinstall
    installAppRequested = Signal(bool)  # create_desktop_shortcut
    uninstallAppRequested = Signal()
    excelSignInRequested = Signal()
    excelSignOutRequested = Signal()
    excelSyncNowRequested = Signal()
    toastRequested = Signal(str, str)

    def __init__(
        self, db: Database, settings: AppSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._theme = settings.theme
        self._scenarios: list[Scenario] = []
        self._editing_scenario: Scenario | None = None
        self._loading_settings = True
        self._loading_scenario = False
        self._scenario_dirty = False
        self._ui_ready = False
        self._latest_update_info: UpdateInfo | None = None
        self._install_status: InstallStatus | None = None
        self._update_checking = False
        self._app_tab_index = -1
        self._excel_tab_index = -1

        self._build_ui()
        self._loading_settings = False
        self.reload()
        self._ui_ready = True

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header (title left, Import/Export flush right — wraps cleanly when narrow)
        hdr = SplitFlowLayout(margin=0, h_spacing=10, v_spacing=6)
        t_lbl = QLabel("Scenarios & Settings")
        t_lbl.setProperty("role", "pageTitle")
        t_lbl.setMinimumWidth(0)
        hdr.addWidget(t_lbl)

        import_btn = QPushButton("Import JSON")
        import_btn.clicked.connect(self._import_json)
        export_btn = QPushButton("Export Backup")
        export_btn.clicked.connect(self._export_json)
        hdr.addWidget(make_inline_group(import_btn, export_btn, spacing=6))
        root.addLayout(hdr)

        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(0)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        # ── Tab 1: Scenario Library ──
        self.tabs.addTab(self._build_scenarios_tab(), "Scenario Library")
        # ── Tab 2: Operators & Providers ──
        self.tabs.addTab(self._build_lookups_tab(), "Operators && Providers")
        # ── Tab 3: Profile & Clipboard ──
        self.tabs.addTab(self._build_profile_tab(), "Profile && Clipboard")
        # ── Tab 4: AI Connector (CLI / API) ──
        self.tabs.addTab(self._build_ai_tab(), "AI Connector (CLI / API)")
        # ── Tab 5: App & Updates (Auto-Scan + Direct PC Installation) ──
        self._app_tab_index = self.tabs.addTab(
            self._build_app_updates_tab(), "App && Updates"
        )
        # ── Tab 6: Excel Online (Live Graph Sync — kept intact, hidden when disabled) ──
        self._excel_tab_index = self.tabs.addTab(
            self._build_excel_online_tab(), "Excel Online (Live)"
        )
        self.tabs.setTabVisible(self._excel_tab_index, EXCEL_ONLINE_UI_ENABLED)
        self.tabs.setTabEnabled(self._excel_tab_index, EXCEL_ONLINE_UI_ENABLED)

    def _build_scenarios_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 0, 0)
        outer.setSpacing(10)

        self.sc_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.sc_splitter.setHandleWidth(4)
        self.sc_splitter.setChildrenCollapsible(False)
        outer.addWidget(self.sc_splitter, 1)

        # Left List (~33%)
        left = QFrame()
        left.setProperty("panel", True)
        left.setMinimumWidth(0)
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(10, 10, 10, 10)
        left_l.setSpacing(8)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        self.sc_filter = QLineEdit()
        self.sc_filter.setMinimumWidth(0)
        self.sc_filter.setClearButtonEnabled(True)
        self.sc_filter.setPlaceholderText("Filter scenarios...")
        self.sc_filter.textChanged.connect(self._render_scenario_list)
        new_btn = QPushButton("+ New")
        new_btn.setProperty("variant", "primary")
        new_btn.clicked.connect(self._new_scenario)
        top_bar.addWidget(self.sc_filter, 1)
        top_bar.addWidget(new_btn)
        left_l.addLayout(top_bar)

        self.sc_list = QListWidget()
        self.sc_list.setMinimumWidth(0)
        self.sc_list.setWordWrap(True)
        self.sc_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sc_list.currentRowChanged.connect(self._on_scenario_selected)
        left_l.addWidget(self.sc_list, 1)
        self.sc_splitter.addWidget(left)

        # Right Editor (~67%) inside ScrollArea
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setMinimumWidth(0)
        right = QFrame()
        right.setProperty("panel", True)
        right.setMinimumWidth(0)
        right.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        r_l = QVBoxLayout(right)
        r_l.setContentsMargins(14, 14, 14, 14)
        r_l.setSpacing(8)

        meta_grid = QGridLayout()
        meta_grid.setHorizontalSpacing(10)
        meta_grid.setVerticalSpacing(6)
        meta_grid.setColumnStretch(0, 1)
        meta_grid.setColumnStretch(1, 1)
        meta_grid.setColumnStretch(2, 1)

        meta_grid.addWidget(self._lbl("SCENARIO TITLE"), 0, 0, 1, 2)
        meta_grid.addWidget(self._lbl("CATEGORY"), 0, 2)

        self.ed_title = self._shrink_edit(QLineEdit())
        self.ed_category = self._shrink_combo(QComboBox())
        self.ed_category.addItems(["Round", "Launch", "Fraud", "Escalation", "General"])

        meta_grid.addWidget(self.ed_title, 1, 0, 1, 2)
        meta_grid.addWidget(self.ed_category, 1, 2)

        meta_grid.addWidget(self._lbl("DEFAULT CASE STATE"), 2, 0)
        meta_grid.addWidget(self._lbl("DEFAULT ACTIONS TAKEN"), 2, 1)
        meta_grid.addWidget(self._lbl("DEFAULT ESCALATED TO"), 2, 2)

        self.ed_state = self._shrink_combo(QComboBox())
        self.ed_state.addItems(CASE_STATES)
        self.ed_actions = self._shrink_combo(QComboBox())
        self.ed_actions.addItems(ACTIONS_TAKEN_OPTIONS)
        self.ed_escalated = self._shrink_combo(QComboBox())
        self.ed_escalated.setEditable(False)
        self.ed_escalated.addItems(ESCALATED_TO_OPTIONS)

        meta_grid.addWidget(self.ed_state, 3, 0)
        meta_grid.addWidget(self.ed_actions, 3, 1)
        meta_grid.addWidget(self.ed_escalated, 3, 2)

        meta_grid.addWidget(self._lbl("DEFAULT COLUMN O STAGE"), 4, 0)
        meta_grid.addWidget(self._lbl("WHERE ISSUE SITS"), 4, 1)
        meta_grid.addWidget(self._lbl("DEFAULT PROVIDER"), 4, 2)

        self.ed_stage = self._shrink_combo(QComboBox())
        self.ed_stage.addItems([v for _, v in SITUATION_STAGES])
        self.ed_where = self._shrink_combo(QComboBox())
        self.ed_where.addItems(WHERE_ISSUE_SITS_OPTIONS)
        self.ed_provider = self._shrink_edit(QLineEdit())
        self.ed_provider.setPlaceholderText("e.g. Evolution")

        meta_grid.addWidget(self.ed_stage, 5, 0)
        meta_grid.addWidget(self.ed_where, 5, 1)
        meta_grid.addWidget(self.ed_provider, 5, 2)

        r_l.addLayout(meta_grid)

        r_l.addWidget(self._lbl("DEFAULT ISSUE SUMMARY"))
        self.ed_summary = self._shrink_edit(QLineEdit())
        r_l.addWidget(self.ed_summary)

        r_l.addWidget(self._lbl("DEFAULT REASONING"))
        self.ed_reasoning = self._shrink_edit(QLineEdit())
        r_l.addWidget(self.ed_reasoning)

        # Variable insertion chips
        r_l.addWidget(self._lbl("STANDARDIZED RESPONSE TEMPLATE (COLUMN L)"))
        chips_row = FlowLayout(h_spacing=4, v_spacing=4)
        for tok in ("[Player ID]", "[Round ID]", "[Game]", "[Time UTC]", "[Amount]", "[Region]"):
            btn = QPushButton(f"+ {tok}")
            btn.setProperty("chip", True)
            btn.clicked.connect(
                lambda checked, t=tok, b=btn: self._insert_template_token(t, b)
            )
            chips_row.addWidget(btn)
        r_l.addLayout(chips_row)

        self.ed_template = QPlainTextEdit()
        self.ed_template.setMinimumWidth(0)
        self.ed_template.setProperty("mono", True)
        self.ed_template.setMinimumHeight(140)
        r_l.addWidget(self.ed_template)

        r_l.addWidget(self._lbl("QA / RUNBOOK TIP SHOWN ON SELECTION"))
        self.ed_tip = self._shrink_edit(QLineEdit())
        r_l.addWidget(self.ed_tip)

        # Follow-up defaults row
        fu_grid = QGridLayout()
        fu_grid.setHorizontalSpacing(10)
        fu_grid.setVerticalSpacing(4)
        fu_grid.setColumnStretch(0, 1)
        fu_grid.setColumnStretch(1, 1)
        fu_grid.setColumnStretch(2, 1)
        fu_grid.addWidget(self._lbl("DEFAULT WHY UNRESOLVED"), 0, 0)
        fu_grid.addWidget(self._lbl("DEFAULT PRIORITY"), 0, 1)
        fu_grid.addWidget(self._lbl("FLAGS"), 0, 2)

        self.ed_why = self._shrink_combo(QComboBox())
        self.ed_why.setEditable(True)
        self.ed_why.addItems([""] + WHY_UNRESOLVED_OPTIONS)
        self.ed_priority = self._shrink_combo(QComboBox())
        self.ed_priority.addItems(PRIORITIES)
        self.ed_money_chk = QCheckBox("Money / Balance Case")

        fu_grid.addWidget(self.ed_why, 1, 0)
        fu_grid.addWidget(self.ed_priority, 1, 1)
        fu_grid.addWidget(self.ed_money_chk, 1, 2)
        r_l.addLayout(fu_grid)

        r_l.addWidget(self._lbl("DEFAULT NEXT ACTION (IF OPEN)"))
        self.ed_next_action = self._shrink_edit(QLineEdit())
        r_l.addWidget(self.ed_next_action)

        # Action Row (Duplicate/Delete left, Unsaved/Save flush right)
        act_row = SplitFlowLayout(margin=0, h_spacing=10, v_spacing=6)
        self.dup_scenario_btn = QPushButton("Duplicate")
        self.dup_scenario_btn.clicked.connect(self._duplicate_scenario)
        del_btn = QPushButton("Delete")
        del_btn.setProperty("variant", "danger")
        del_btn.clicked.connect(self._delete_scenario)
        self.scenario_dirty_lbl = QLabel("")
        self.scenario_dirty_lbl.setProperty("mono", True)
        self.save_scenario_btn = QPushButton("Save Scenario Changes")
        self.save_scenario_btn.setProperty("variant", "primary")
        self.save_scenario_btn.setMinimumHeight(34)
        self.save_scenario_btn.clicked.connect(self._save_scenario)

        act_row.addWidget(make_inline_group(self.dup_scenario_btn, del_btn, spacing=8))
        act_row.addWidget(
            make_flow_group(self.scenario_dirty_lbl, self.save_scenario_btn, h_spacing=8, v_spacing=5)
        )
        r_l.addLayout(act_row)

        # Mark scenario editor dirty whenever any editable field changes
        for w in (
            self.ed_title,
            self.ed_provider,
            self.ed_summary,
            self.ed_reasoning,
            self.ed_tip,
            self.ed_next_action,
        ):
            w.textChanged.connect(self._mark_scenario_dirty)
        for cb in (
            self.ed_category,
            self.ed_state,
            self.ed_actions,
            self.ed_escalated,
            self.ed_stage,
            self.ed_where,
            self.ed_why,
            self.ed_priority,
        ):
            cb.currentTextChanged.connect(self._mark_scenario_dirty)
        self.ed_template.textChanged.connect(self._mark_scenario_dirty)
        self.ed_money_chk.toggled.connect(self._mark_scenario_dirty)

        # Bottom summary cards matching Stitch scenarios-settings.png
        self.summary_cards_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.summary_cards_layout.setSpacing(10)

        prof_card = QFrame()
        prof_card.setProperty("panel", True)
        prof_card.setMinimumWidth(0)
        pc_l = QVBoxLayout(prof_card)
        pc_l.setContentsMargins(12, 10, 12, 10)
        pc_l.setSpacing(4)
        pc_title = QLabel("Profile & Excel Clipboard")
        pc_title.setStyleSheet("font-weight: 600;")
        pc_title.setWordWrap(True)
        pc_title.setMinimumWidth(0)
        self.summary_profile_lbl = QLabel("")
        self.summary_profile_lbl.setProperty("mono", True)
        self.summary_profile_lbl.setProperty("role", "hint")
        self.summary_profile_lbl.setWordWrap(True)
        self.summary_profile_lbl.setMinimumWidth(0)
        self.summary_profile_lbl.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        pc_l.addWidget(pc_title)
        pc_l.addWidget(self.summary_profile_lbl)

        ai_card = QFrame()
        ai_card.setProperty("panel", True)
        ai_card.setMinimumWidth(0)
        ac_l = QVBoxLayout(ai_card)
        ac_l.setContentsMargins(12, 10, 12, 10)
        ac_l.setSpacing(4)
        ac_hdr = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=4)
        ac_t = QLabel("AI Connector (agy / CLI)")
        ac_t.setStyleSheet("font-weight: 600;")
        self.summary_ai_badge = QLabel("CLI")
        ac_cfg = QPushButton("Configure")
        ac_cfg.setProperty("chip", True)
        ac_cfg.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        ac_hdr.addWidget(make_inline_group(ac_t, self.summary_ai_badge, spacing=6))
        ac_hdr.addWidget(ac_cfg)
        self.summary_ai_desc = QLabel("")
        self.summary_ai_desc.setProperty("mono", True)
        self.summary_ai_desc.setProperty("role", "hint")
        self.summary_ai_desc.setWordWrap(True)
        self.summary_ai_desc.setMinimumWidth(0)
        self.summary_ai_desc.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        ac_l.addLayout(ac_hdr)
        ac_l.addWidget(self.summary_ai_desc)

        self.summary_cards_layout.addWidget(prof_card, 1)
        self.summary_cards_layout.addWidget(ai_card, 1)
        r_l.addLayout(self.summary_cards_layout)

        right_scroll.setWidget(right)
        self.sc_splitter.addWidget(right_scroll)
        self.sc_splitter.setStretchFactor(0, 1)
        self.sc_splitter.setStretchFactor(1, 2)
        self.sc_splitter.setSizes([280, 720])
        return tab

    def _build_lookups_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 0, 0)
        outer.setSpacing(0)

        self.lookups_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.lookups_splitter.setHandleWidth(4)
        self.lookups_splitter.setChildrenCollapsible(False)
        outer.addWidget(self.lookups_splitter, 1)

        # Operators pane
        op_panel = QFrame()
        op_panel.setProperty("panel", True)
        op_panel.setMinimumWidth(0)
        op_l = QVBoxLayout(op_panel)
        op_l.setContentsMargins(14, 14, 14, 14)
        op_l.setSpacing(8)
        op_l.addWidget(self._lbl("NORMALIZED OPERATORS / CUSTOMERS"))
        op_add_row = QHBoxLayout()
        self.new_op_input = self._shrink_edit(QLineEdit())
        self.new_op_input.setPlaceholderText("Add operator name (e.g. TechBridge)...")
        self.op_add_btn = QPushButton("Add")
        self.op_add_btn.setProperty("variant", "primary")
        self.op_add_btn.clicked.connect(
            lambda: self._add_lookup("operator", self.new_op_input, self.op_add_btn, self.op_list)
        )
        self.new_op_input.returnPressed.connect(self.op_add_btn.click)
        op_add_row.addWidget(self.new_op_input, 1)
        op_add_row.addWidget(self.op_add_btn)
        op_l.addLayout(op_add_row)
        self.op_list = QListWidget()
        self.op_list.setMinimumWidth(0)
        op_l.addWidget(self.op_list, 1)
        op_del = QPushButton("Remove Selected Operator")
        op_del.setProperty("variant", "danger")
        op_del.clicked.connect(lambda: self._remove_lookup("operator", self.op_list))
        op_l.addWidget(op_del)

        # Providers pane
        pr_panel = QFrame()
        pr_panel.setProperty("panel", True)
        pr_panel.setMinimumWidth(0)
        pr_l = QVBoxLayout(pr_panel)
        pr_l.setContentsMargins(14, 14, 14, 14)
        pr_l.setSpacing(8)
        pr_l.addWidget(self._lbl("NORMALIZED PROVIDERS"))
        pr_add_row = QHBoxLayout()
        self.new_pr_input = self._shrink_edit(QLineEdit())
        self.new_pr_input.setPlaceholderText("Add provider name (e.g. Evolution)...")
        self.pr_add_btn = QPushButton("Add")
        self.pr_add_btn.setProperty("variant", "primary")
        self.pr_add_btn.clicked.connect(
            lambda: self._add_lookup("provider", self.new_pr_input, self.pr_add_btn, self.pr_list)
        )
        self.new_pr_input.returnPressed.connect(self.pr_add_btn.click)
        pr_add_row.addWidget(self.new_pr_input, 1)
        pr_add_row.addWidget(self.pr_add_btn)
        pr_l.addLayout(pr_add_row)
        self.pr_list = QListWidget()
        self.pr_list.setMinimumWidth(0)
        pr_l.addWidget(self.pr_list, 1)
        pr_del = QPushButton("Remove Selected Provider")
        pr_del.setProperty("variant", "danger")
        pr_del.clicked.connect(lambda: self._remove_lookup("provider", self.pr_list))
        pr_l.addWidget(pr_del)

        self.lookups_splitter.addWidget(op_panel)
        self.lookups_splitter.addWidget(pr_panel)
        self.lookups_splitter.setStretchFactor(0, 1)
        self.lookups_splitter.setStretchFactor(1, 1)
        return tab

    def _build_profile_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(0)
        tab = QWidget()
        tab.setMinimumWidth(0)
        tab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 8, 10)

        card = QFrame()
        card.setProperty("panel", True)
        card.setMinimumWidth(0)
        card.setMaximumWidth(680)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(10)

        cl.addWidget(self._lbl("DEFAULT TEAM MEMBER (EXCEL COLUMN D)"))
        self.prof_member = self._shrink_edit(QLineEdit(self.settings.team_member))
        self.prof_member.editingFinished.connect(self._auto_save_settings)
        cl.addWidget(self.prof_member)

        cl.addWidget(self._lbl("DEFAULT SHIFT (EXCEL COLUMN C)"))
        self.prof_shift = self._shrink_combo(QComboBox())
        self.prof_shift.addItems(SHIFTS)
        self.prof_shift.setCurrentText(self.settings.default_shift)
        self.prof_shift.currentTextChanged.connect(self._auto_save_settings)
        cl.addWidget(self.prof_shift)

        cl.addWidget(self._lbl("EXCEL ONLINE CLIPBOARD FORMAT"))
        self.prof_clip_mode = self._shrink_combo(QComboBox())
        self.prof_clip_mode.addItem(
            "TSV Values Only — Preserves Excel Table Formatting (Recommended)", "tsv_only"
        )
        self.prof_clip_mode.addItem(
            "TSV Single-Line — Preserves Formatting & Flattens Cell Newlines", "tsv_single_line"
        )
        self.prof_clip_mode.addItem(
            "HTML Table + TSV (Legacy — Use Ctrl+Shift+V in Excel to Keep Styles)", "html_and_tsv"
        )
        idx = self.prof_clip_mode.findData(self.settings.clipboard_mode)
        if idx >= 0:
            self.prof_clip_mode.setCurrentIndex(idx)
        self.prof_clip_mode.currentIndexChanged.connect(self._auto_save_settings)
        cl.addWidget(self.prof_clip_mode)

        self.prof_inc_opt = QCheckBox("Include Optional Technical Columns (Q-Z) by default when copying")
        self.prof_inc_opt.setChecked(self.settings.include_optional_on_copy)
        self.prof_inc_opt.toggled.connect(self._auto_save_settings)
        cl.addWidget(self.prof_inc_opt)

        cl.addWidget(self._lbl("WATCH FOLDER — READ-ONLY SHEET SYNC (.XLSX / .CSV)"))
        wf_row = QHBoxLayout()
        wf_row.setSpacing(6)
        self.prof_watch_dir = self._shrink_edit(QLineEdit(self.settings.sheet_watch_dir))
        self.prof_watch_dir.setProperty("mono", True)
        self.prof_watch_dir.setPlaceholderText("Path to folder watched for Backlog Cases .xlsx / .csv")
        self.prof_watch_dir.editingFinished.connect(self._auto_save_settings)
        wf_browse = QPushButton("Browse...")
        wf_browse.clicked.connect(self._browse_watch_dir)
        wf_row.addWidget(self.prof_watch_dir, 1)
        wf_row.addWidget(wf_browse)
        cl.addLayout(wf_row)

        wf_hint = QLabel(
            "Drop an exported Backlog Cases .xlsx or .csv file into this folder to auto-sync the read-only Sheet View without modifying the original spreadsheet. All changes in this tab auto-save to SQLite."
        )
        wf_hint.setWordWrap(True)
        wf_hint.setMinimumWidth(0)
        wf_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        wf_hint.setProperty("role", "hint")
        cl.addWidget(wf_hint)

        self.save_prof_btn = QPushButton("Save Profile & Clipboard Settings")
        self.save_prof_btn.setProperty("variant", "primary")
        self.save_prof_btn.setMinimumHeight(34)
        self.save_prof_btn.clicked.connect(self._save_profile_settings)
        cl.addWidget(self.save_prof_btn)

        outer.addWidget(card)
        outer.addStretch()
        scroll.setWidget(tab)
        return scroll

    def _build_ai_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(0)
        tab = QWidget()
        tab.setMinimumWidth(0)
        tab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 10, 10)
        outer.setSpacing(12)

        # Card 1: AI Connector (CLI / API)
        card = QFrame()
        card.setProperty("panel", True)
        card.setMinimumWidth(0)
        card.setMaximumWidth(760)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(10)

        title = QLabel("AI Connector (Antigravity CLI & Subprocess Tools)")
        title.setProperty("role", "pageTitle")
        title.setWordWrap(True)
        title.setMinimumWidth(0)
        cl.addWidget(title)

        desc = QLabel(
            "Powers Quick Case 'AI Auto-Fill' (text, notes & screenshots), 'AI Polish' (guardrail-safe editing), "
            "and 'AI Sheet Learning' (continuous knowledge feedback from Backlog Cases). "
            "All preference changes save automatically to SQLite."
        )
        desc.setWordWrap(True)
        desc.setMinimumWidth(0)
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        desc.setProperty("role", "pageSubtitle")
        cl.addWidget(desc)

        cl.addWidget(self._lbl("CONNECTOR MODE"))
        self.ai_mode_combo = self._shrink_combo(QComboBox())
        self.ai_mode_combo.addItem("CLI Subprocess (agy / gemini / claude / ollama)", "cli")
        self.ai_mode_combo.addItem("HTTP API (v2 placeholder)", "api")
        idx = self.ai_mode_combo.findData(self.settings.ai_mode)
        if idx >= 0:
            self.ai_mode_combo.setCurrentIndex(idx)
        self.ai_mode_combo.currentIndexChanged.connect(self._auto_save_settings)
        cl.addWidget(self.ai_mode_combo)

        cl.addWidget(self._lbl("QUICK CLI PRESETS (AUTO-SAVES)"))
        preset_row = FlowLayout(h_spacing=5, v_spacing=5)
        for label, cmd_str in [
            ("agy (Hydrogen Fast)", "agy --model gemini-4-hydrogen-low"),
            ("agy (Carbon)", "agy --model gemini-4-carbon-medium"),
            ("agy (Neon)", "agy --model gemini-4-neon-medium"),
            ("gemini", "gemini"),
            ("claude", "claude"),
            ("ollama", "ollama run llama3"),
        ]:
            pbtn = QPushButton(label)
            pbtn.setProperty("chip", True)
            pbtn.clicked.connect(
                lambda checked, c=cmd_str, b=pbtn: self._apply_cli_preset(c, b)
            )
            preset_row.addWidget(pbtn)
        cl.addLayout(preset_row)

        cl.addWidget(self._lbl("CLI COMMAND (WHEN MODE = CLI)"))
        cli_row = QHBoxLayout()
        self.ai_cli_input = self._shrink_edit(QLineEdit(self.settings.ai_cli_command))
        self.ai_cli_input.setProperty("mono", True)
        self.ai_cli_input.setPlaceholderText("e.g. agy --model gemini-4-hydrogen-low")
        self.ai_cli_input.editingFinished.connect(self._auto_save_settings)
        self.test_cli_btn = QPushButton("Test CLI on PATH")
        self.test_cli_btn.clicked.connect(self._test_ai_cli)
        cli_row.addWidget(self.ai_cli_input, 1)
        cli_row.addWidget(self.test_cli_btn)
        cl.addLayout(cli_row)

        self.ai_cli_status = QLabel("")
        self.ai_cli_status.setProperty("mono", True)
        self.ai_cli_status.setProperty("role", "hint")
        self.ai_cli_status.setWordWrap(True)
        self.ai_cli_status.setMinimumWidth(0)
        cl.addWidget(self.ai_cli_status)

        cl.addWidget(self._lbl("HTTP API ENDPOINT & MODEL (WHEN MODE = API)"))
        self.ai_endpoint_input = self._shrink_edit(QLineEdit(self.settings.ai_api_endpoint))
        self.ai_endpoint_input.setProperty("mono", True)
        self.ai_endpoint_input.setPlaceholderText("https://generativelanguage.googleapis.com/...")
        self.ai_endpoint_input.editingFinished.connect(self._auto_save_settings)
        self.ai_model_input = self._shrink_edit(QLineEdit(self.settings.ai_api_model))
        self.ai_model_input.setProperty("mono", True)
        self.ai_model_input.setPlaceholderText("gemini-4-hydrogen-low")
        self.ai_model_input.editingFinished.connect(self._auto_save_settings)
        cl.addWidget(self.ai_endpoint_input)
        cl.addWidget(self.ai_model_input)

        self.save_ai_btn = QPushButton("Save AI Connector Preferences")
        self.save_ai_btn.setProperty("variant", "primary")
        self.save_ai_btn.setMinimumHeight(34)
        self.save_ai_btn.clicked.connect(self._save_profile_settings)
        cl.addWidget(self.save_ai_btn)
        outer.addWidget(card)

        # Card 2: AI Sheet Knowledge & Continuous Feedback Loop
        fb_card = QFrame()
        fb_card.setProperty("panel", True)
        fb_card.setMinimumWidth(0)
        fb_card.setMaximumWidth(760)
        fbl = QVBoxLayout(fb_card)
        fbl.setContentsMargins(16, 16, 16, 16)
        fbl.setSpacing(10)

        fb_hdr = SplitFlowLayout(margin=0, h_spacing=10, v_spacing=6)
        fb_title = QLabel("AI Continuous Feedback & Sheet Memory")
        fb_title.setProperty("role", "pageTitle")
        fb_hdr.addWidget(fb_title)

        self.open_ai_learn_btn = QPushButton("Learn from Sheet with AI  [Ctrl+Shift+L]")
        self.open_ai_learn_btn.setProperty("variant", "primary")
        self.open_ai_learn_btn.setMinimumHeight(32)
        self.open_ai_learn_btn.clicked.connect(self.aiLearnRequested.emit)
        fb_hdr.addWidget(self.open_ai_learn_btn)
        fbl.addLayout(fb_hdr)

        self.ai_sheet_memory_chk = QCheckBox(
            "Feed similar approved Backlog Cases && active Learned QA Rules into AI Auto-Fill && AI Polish"
        )
        self.ai_sheet_memory_chk.setChecked(self.settings.ai_use_sheet_memory)
        self.ai_sheet_memory_chk.toggled.connect(self._auto_save_settings)
        fbl.addWidget(self.ai_sheet_memory_chk)

        self.ai_notify_learning_chk = QCheckBox(
            "Notify when an updated spreadsheet adds new/changed rows ready for AI Learning"
        )
        self.ai_notify_learning_chk.setChecked(self.settings.ai_notify_sheet_learning)
        self.ai_notify_learning_chk.toggled.connect(self._auto_save_settings)
        fbl.addWidget(self.ai_notify_learning_chk)

        self.knowledge_stats_lbl = QLabel("")
        self.knowledge_stats_lbl.setProperty("mono", True)
        self.knowledge_stats_lbl.setProperty("role", "hint")
        self.knowledge_stats_lbl.setWordWrap(True)
        self.knowledge_stats_lbl.setMinimumWidth(0)
        self.knowledge_stats_lbl.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        fbl.addWidget(self.knowledge_stats_lbl)

        self.last_run_lbl = QLabel("")
        self.last_run_lbl.setProperty("role", "hint")
        self.last_run_lbl.setWordWrap(True)
        self.last_run_lbl.setMinimumWidth(0)
        self.last_run_lbl.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        fbl.addWidget(self.last_run_lbl)

        fbl.addWidget(self._lbl("APPROVED LEARNED QA RULES (INJECTED INTO AI PROMPTS)"))
        self.rules_list = QListWidget()
        self.rules_list.setMinimumWidth(0)
        self.rules_list.setMinimumHeight(130)
        self.rules_list.setMaximumHeight(220)
        self.rules_list.setWordWrap(True)
        self.rules_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rules_list.itemChanged.connect(self._on_rule_item_toggled)
        fbl.addWidget(self.rules_list)

        rule_btns = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        rule_hint = QLabel("Uncheck a rule to pause it, or remove it permanently.")
        rule_hint.setProperty("role", "hint")
        rule_hint.setWordWrap(True)
        rule_btns.addWidget(rule_hint)
        self.del_rule_btn = QPushButton("Remove Selected Rule")
        self.del_rule_btn.setProperty("variant", "danger")
        self.del_rule_btn.clicked.connect(self._delete_selected_rule)
        rule_btns.addWidget(self.del_rule_btn)
        fbl.addLayout(rule_btns)

        outer.addWidget(fb_card)
        outer.addStretch()
        scroll.setWidget(tab)
        return scroll

    def _build_app_updates_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(0)
        tab = QWidget()
        tab.setMinimumWidth(0)
        tab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 10, 10)
        outer.setSpacing(12)

        # Card 1: Software Updates Scanner
        upd_card = QFrame()
        upd_card.setProperty("panel", True)
        upd_card.setMinimumWidth(0)
        upd_card.setMaximumWidth(760)
        ul = QVBoxLayout(upd_card)
        ul.setContentsMargins(16, 16, 16, 16)
        ul.setSpacing(10)

        uhdr = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        utitle = QLabel("Software Updates (GitHub Releases Scanner)")
        utitle.setProperty("role", "pageTitle")
        uhdr.addWidget(utitle)
        self.update_status_badge = QLabel(f"v{APP_VERSION}")
        self.update_status_badge.setProperty("mono", True)
        uhdr.addWidget(self.update_status_badge)
        ul.addLayout(uhdr)

        udesc = QLabel(
            f"Scans github.com/{GITHUB_REPO}/releases for newer versions, verifies the SHA-256 checksum, "
            "and updates GV Support Desk directly in place without manual downloads."
        )
        udesc.setWordWrap(True)
        udesc.setMinimumWidth(0)
        udesc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        udesc.setProperty("role", "pageSubtitle")
        ul.addWidget(udesc)

        self.auto_update_chk = QCheckBox(
            "Automatically scan for app updates in the background on startup"
        )
        self.auto_update_chk.setChecked(self.settings.auto_check_updates)
        self.auto_update_chk.toggled.connect(self._auto_save_settings)
        ul.addWidget(self.auto_update_chk)

        self.update_detail_lbl = QLabel(
            f"Installed version: v{APP_VERSION}  ·  Click 'Check for Updates Now' to scan GitHub Releases."
        )
        self.update_detail_lbl.setProperty("mono", True)
        self.update_detail_lbl.setProperty("role", "hint")
        self.update_detail_lbl.setWordWrap(True)
        self.update_detail_lbl.setMinimumWidth(0)
        self.update_detail_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ul.addWidget(self.update_detail_lbl)

        ubtns = FlowLayout(h_spacing=8, v_spacing=6)
        self.check_updates_btn = QPushButton("Check for Updates Now")
        self.check_updates_btn.setProperty("variant", "primary")
        self.check_updates_btn.setMinimumHeight(34)
        self.check_updates_btn.clicked.connect(self.checkUpdatesRequested.emit)

        self.open_update_btn = QPushButton("View Release && Install...")
        self.open_update_btn.setMinimumHeight(34)
        self.open_update_btn.clicked.connect(lambda: self.openUpdateDialogRequested.emit(False))

        self.open_releases_web_btn = QPushButton("Open GitHub Releases")
        self.open_releases_web_btn.setMinimumHeight(34)
        self.open_releases_web_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(GITHUB_RELEASES_PAGE_URL))
        )

        ubtns.addWidget(self.check_updates_btn)
        ubtns.addWidget(self.open_update_btn)
        ubtns.addWidget(self.open_releases_web_btn)
        ul.addLayout(ubtns)
        outer.addWidget(upd_card)

        # Card 2: Direct PC Installation
        inst_card = QFrame()
        inst_card.setProperty("panel", True)
        inst_card.setMinimumWidth(0)
        inst_card.setMaximumWidth(760)
        il = QVBoxLayout(inst_card)
        il.setContentsMargins(16, 16, 16, 16)
        il.setSpacing(10)

        ihdr = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        ititle = QLabel("Direct PC Installation (Native Desktop App)")
        ititle.setProperty("role", "pageTitle")
        ihdr.addWidget(ititle)
        self.install_status_badge = QLabel("Checking...")
        self.install_status_badge.setProperty("mono", True)
        ihdr.addWidget(self.install_status_badge)
        il.addLayout(ihdr)

        idesc = QLabel(
            "Install GV Support Desk directly onto this computer as a native desktop application "
            "(Start Menu / Application Menu, Desktop icon, and automatic in-place updates) — no need to "
            "manually download and manage release files. Your local database and sheet_sync/ files are always preserved."
        )
        idesc.setWordWrap(True)
        idesc.setMinimumWidth(0)
        idesc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        idesc.setProperty("role", "pageSubtitle")
        il.addWidget(idesc)

        self.install_detail_lbl = QLabel("")
        self.install_detail_lbl.setProperty("mono", True)
        self.install_detail_lbl.setProperty("role", "hint")
        self.install_detail_lbl.setWordWrap(True)
        self.install_detail_lbl.setMinimumWidth(0)
        self.install_detail_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        il.addWidget(self.install_detail_lbl)

        self.install_desktop_chk = QCheckBox("Also create a Desktop shortcut")
        self.install_desktop_chk.setChecked(True)
        il.addWidget(self.install_desktop_chk)

        ibtns = FlowLayout(h_spacing=8, v_spacing=6)
        self.install_pc_btn = QPushButton("Install App on This PC")
        self.install_pc_btn.setProperty("variant", "primary")
        self.install_pc_btn.setMinimumHeight(34)
        self.install_pc_btn.clicked.connect(
            lambda: self.installAppRequested.emit(self.install_desktop_chk.isChecked())
        )

        self.install_standalone_btn = QPushButton("Download && Install Standalone Release")
        self.install_standalone_btn.setMinimumHeight(34)
        self.install_standalone_btn.clicked.connect(
            lambda: self.openUpdateDialogRequested.emit(True)
        )

        self.uninstall_pc_btn = QPushButton("Uninstall App (Keep Data)")
        self.uninstall_pc_btn.setProperty("variant", "danger")
        self.uninstall_pc_btn.setMinimumHeight(34)
        self.uninstall_pc_btn.clicked.connect(self._confirm_uninstall_app)

        ibtns.addWidget(self.install_pc_btn)
        ibtns.addWidget(self.install_standalone_btn)
        ibtns.addWidget(self.uninstall_pc_btn)
        il.addLayout(ibtns)

        # Quick 1-command direct bootstrap installers for setting up another PC
        il.addWidget(self._lbl("ONE-COMMAND DIRECT INSTALL ON ANOTHER PC (NO MANUAL RELEASE DOWNLOAD)"))

        win_row = QHBoxLayout()
        win_row.setSpacing(6)
        win_lbl = QLabel("Windows (PowerShell):")
        win_lbl.setProperty("role", "hint")
        win_cmd = self._shrink_edit(QLineEdit(WINDOWS_ONE_LINE_INSTALL))
        win_cmd.setProperty("mono", True)
        win_cmd.setReadOnly(True)
        win_copy = QPushButton("Copy")
        win_copy.setProperty("chip", True)
        win_copy.clicked.connect(
            lambda: self._copy_install_oneliner(WINDOWS_ONE_LINE_INSTALL, win_copy, "Windows")
        )
        win_row.addWidget(win_lbl)
        win_row.addWidget(win_cmd, 1)
        win_row.addWidget(win_copy)
        il.addLayout(win_row)

        lin_row = QHBoxLayout()
        lin_row.setSpacing(6)
        lin_lbl = QLabel("Linux (Terminal):")
        lin_lbl.setProperty("role", "hint")
        lin_cmd = self._shrink_edit(QLineEdit(LINUX_ONE_LINE_INSTALL))
        lin_cmd.setProperty("mono", True)
        lin_cmd.setReadOnly(True)
        lin_copy = QPushButton("Copy")
        lin_copy.setProperty("chip", True)
        lin_copy.clicked.connect(
            lambda: self._copy_install_oneliner(LINUX_ONE_LINE_INSTALL, lin_copy, "Linux")
        )
        lin_row.addWidget(lin_lbl)
        lin_row.addWidget(lin_cmd, 1)
        lin_row.addWidget(lin_copy)
        il.addLayout(lin_row)

        outer.addWidget(inst_card)
        outer.addStretch()
        scroll.setWidget(tab)
        return scroll

    def _copy_install_oneliner(self, cmd: str, btn: QPushButton, os_name: str) -> None:
        copy_plain_text(cmd)
        flash_button_confirm(btn, "Copied", kind="ok", duration_ms=1000, theme=self._theme)
        self.toastRequested.emit(f"Copied {os_name} direct install command!", "ok")

    def _confirm_uninstall_app(self) -> None:
        ans = QMessageBox.question(
            self,
            "Uninstall GV Support Desk",
            "Remove the installed desktop application, launcher, and shortcuts from this PC?\n\n"
            f"Your database and sheet_sync/ data in:\n{DATA_DIR}\nwill NOT be deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.uninstallAppRequested.emit()

    def _build_excel_online_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(0)
        tab = QWidget()
        tab.setMinimumWidth(0)
        tab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 10, 10)
        outer.setSpacing(12)

        # Card 1: Connection Status & Account Controls
        conn_card = QFrame()
        conn_card.setProperty("panel", True)
        conn_card.setMinimumWidth(0)
        conn_card.setMaximumWidth(760)
        cl = QVBoxLayout(conn_card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(10)

        hdr = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=6)
        title = QLabel("Excel Online Live Sync (Microsoft Graph — Read-Only)")
        title.setProperty("role", "pageTitle")
        hdr.addWidget(title)
        self.excel_conn_badge = QLabel("Disconnected")
        self.excel_conn_badge.setProperty("mono", True)
        hdr.addWidget(self.excel_conn_badge)
        cl.addLayout(hdr)

        desc = QLabel(
            "Sign in with your corporate or personal Microsoft account via OAuth 2.0 to automatically "
            "read live updates from the shared Backlog Cases workbook in Excel Online — 100% read-only "
            "(never locks or edits the spreadsheet). Feeds Live Sheet View, duplicate-ticket guardrails, "
            "Shift Handover, and the AI Sheet Knowledge loop automatically."
        )
        desc.setWordWrap(True)
        desc.setMinimumWidth(0)
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        desc.setProperty("role", "pageSubtitle")
        cl.addWidget(desc)

        btn_row = FlowLayout(h_spacing=8, v_spacing=6)
        self.excel_signin_btn = QPushButton("Sign in with Microsoft")
        self.excel_signin_btn.setProperty("variant", "primary")
        self.excel_signin_btn.setMinimumHeight(34)
        self.excel_signin_btn.clicked.connect(self._on_excel_signin_clicked)

        self.excel_sync_now_btn = QPushButton("Sync Now")
        self.excel_sync_now_btn.setMinimumHeight(34)
        self.excel_sync_now_btn.setEnabled(False)
        self.excel_sync_now_btn.clicked.connect(self._on_excel_sync_clicked)

        self.excel_signout_btn = QPushButton("Sign out")
        self.excel_signout_btn.setProperty("variant", "danger")
        self.excel_signout_btn.setMinimumHeight(34)
        self.excel_signout_btn.hide()
        self.excel_signout_btn.clicked.connect(self.excelSignOutRequested.emit)

        btn_row.addWidget(self.excel_signin_btn)
        btn_row.addWidget(self.excel_sync_now_btn)
        btn_row.addWidget(self.excel_signout_btn)
        cl.addLayout(btn_row)

        self.excel_status_lbl = QLabel(
            "Configure your Azure Application (Client) ID and paste the Excel Online link below, then click 'Sign in with Microsoft'."
        )
        self.excel_status_lbl.setProperty("mono", True)
        self.excel_status_lbl.setWordWrap(True)
        self.excel_status_lbl.setMinimumWidth(0)
        self.excel_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.excel_status_lbl.setProperty("role", "hint")
        cl.addWidget(self.excel_status_lbl)
        outer.addWidget(conn_card)

        # Card 2: Workbook Link & Polling Schedule
        wb_card = QFrame()
        wb_card.setProperty("panel", True)
        wb_card.setMinimumWidth(0)
        wb_card.setMaximumWidth(760)
        wl = QVBoxLayout(wb_card)
        wl.setContentsMargins(16, 16, 16, 16)
        wl.setSpacing(10)

        wl.addWidget(self._lbl("EXCEL ONLINE / SHAREPOINT SHARING LINK (PASTE FROM BROWSER)"))
        self.excel_url_input = self._shrink_edit(QLineEdit(self.settings.excel_share_url))
        self.excel_url_input.setProperty("mono", True)
        self.excel_url_input.setPlaceholderText(
            "https://<company>.sharepoint.com/:x:/r/sites/.../Backlog%20Cases.xlsx..."
        )
        self.excel_url_input.editingFinished.connect(self._auto_save_settings)
        wl.addWidget(self.excel_url_input)

        wl.addWidget(self._lbl("WORKSHEET NAME (OPTIONAL — BLANK AUTO-DETECTS 'CASE LOG' / 'BACKLOG')"))
        self.excel_sheet_input = self._shrink_edit(QLineEdit(self.settings.excel_sheet_name))
        self.excel_sheet_input.setPlaceholderText("Leave blank to auto-detect Case Log tab")
        self.excel_sheet_input.editingFinished.connect(self._auto_save_settings)
        wl.addWidget(self.excel_sheet_input)

        poll_row = FlowLayout(h_spacing=10, v_spacing=6)
        self.excel_poll_chk = QCheckBox("Enable automatic live background polling")
        self.excel_poll_chk.setChecked(self.settings.excel_poll_enabled)
        self.excel_poll_chk.toggled.connect(self._auto_save_settings)
        poll_row.addWidget(self.excel_poll_chk)

        poll_lbl = QLabel("Interval:")
        poll_lbl.setProperty("role", "hint")
        self.excel_interval_combo = self._shrink_combo(QComboBox())
        for sec in EXCEL_POLL_INTERVALS:
            label = f"Every {sec}s" if sec < 60 else f"Every {sec // 60} min"
            self.excel_interval_combo.addItem(label, sec)
        idx = self.excel_interval_combo.findData(self.settings.excel_poll_interval_sec)
        self.excel_interval_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self.excel_interval_combo.currentIndexChanged.connect(self._auto_save_settings)
        poll_row.addWidget(poll_lbl)
        poll_row.addWidget(self.excel_interval_combo)
        wl.addLayout(poll_row)
        outer.addWidget(wb_card)

        # Card 3: Microsoft Entra ID App Registration (OAuth 2.0 Public Client)
        app_card = QFrame()
        app_card.setProperty("panel", True)
        app_card.setMinimumWidth(0)
        app_card.setMaximumWidth(760)
        al = QVBoxLayout(app_card)
        al.setContentsMargins(16, 16, 16, 16)
        al.setSpacing(10)

        al.addWidget(self._lbl("AZURE ENTRA ID APPLICATION (CLIENT) ID"))
        self.excel_client_id_input = self._shrink_edit(QLineEdit(self.settings.excel_client_id))
        self.excel_client_id_input.setProperty("mono", True)
        self.excel_client_id_input.setPlaceholderText("e.g. 00000000-0000-0000-0000-000000000000")
        self.excel_client_id_input.editingFinished.connect(self._auto_save_settings)
        al.addWidget(self.excel_client_id_input)

        al.addWidget(self._lbl("TENANT / AUTHORITY ('common', 'organizations', OR CORPORATE TENANT ID)"))
        self.excel_tenant_combo = self._shrink_combo(QComboBox())
        self.excel_tenant_combo.setEditable(True)
        self.excel_tenant_combo.addItems(["common", "organizations"])
        self.excel_tenant_combo.setCurrentText(self.settings.excel_tenant_id or "common")
        self.excel_tenant_combo.currentTextChanged.connect(self._auto_save_settings)
        al.addWidget(self.excel_tenant_combo)

        guide = QLabel(
            "One-time Entra ID Setup (2 min in portal.azure.com -> Entra ID -> App registrations -> New registration):\n"
            "  1. Supported account types: Multitenant + Personal (or your org directory)\n"
            "  2. Authentication -> Add platform -> Mobile and desktop applications -> Redirect URI: http://localhost\n"
            "  3. API permissions -> Microsoft Graph -> Delegated -> User.Read & Files.Read.All (read-only)\n"
            "  4. Copy Application (client) ID into the field above (all changes auto-save to SQLite)."
        )
        guide.setWordWrap(True)
        guide.setMinimumWidth(0)
        guide.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        guide.setProperty("mono", True)
        guide.setProperty("role", "hint")
        al.addWidget(guide)

        self.save_excel_btn = QPushButton("Save Excel Online Settings")
        self.save_excel_btn.setProperty("variant", "primary")
        self.save_excel_btn.setMinimumHeight(34)
        self.save_excel_btn.clicked.connect(self._save_profile_settings)
        al.addWidget(self.save_excel_btn)

        outer.addWidget(app_card)
        outer.addStretch()
        scroll.setWidget(tab)
        return scroll

    @staticmethod
    def _shrink_combo(cb: QComboBox) -> QComboBox:
        cb.setMinimumWidth(0)
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(5)
        return cb

    @staticmethod
    def _shrink_edit(le: QLineEdit) -> QLineEdit:
        le.setMinimumWidth(0)
        return le

    @staticmethod
    def _lbl(text: str) -> QLabel:
        l = QLabel(text)
        l.setProperty("role", "fieldLabel")
        l.setMinimumWidth(0)
        l.setWordWrap(True)
        return l

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        w = self.width()
        if hasattr(self, "sc_splitter"):
            want_sc = Qt.Orientation.Horizontal if w >= 860 else Qt.Orientation.Vertical
            if self.sc_splitter.orientation() != want_sc:
                self.sc_splitter.setOrientation(want_sc)
                if want_sc == Qt.Orientation.Horizontal:
                    self.sc_splitter.setSizes([max(230, int(w * 0.28)), max(480, int(w * 0.72))])
                else:
                    h = max(480, self.height())
                    self.sc_splitter.setSizes([int(h * 0.34), int(h * 0.66)])
        if hasattr(self, "lookups_splitter"):
            want_lk = Qt.Orientation.Horizontal if w >= 660 else Qt.Orientation.Vertical
            if self.lookups_splitter.orientation() != want_lk:
                self.lookups_splitter.setOrientation(want_lk)
        if hasattr(self, "summary_cards_layout"):
            want_dir = (
                QBoxLayout.Direction.LeftToRight
                if w >= 860
                else QBoxLayout.Direction.TopToBottom
            )
            if self.summary_cards_layout.direction() != want_dir:
                self.summary_cards_layout.setDirection(want_dir)

    # ── Logic ──────────────────────────────────────────────────────────────

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        t = get_tokens(mode)
        self.open_ai_learn_btn.setIcon(make_icon("spark", t["accent_ink"], 14))
        self.excel_signin_btn.setIcon(make_icon("cloud", t["accent_ink"], 14))
        self.check_updates_btn.setIcon(make_icon("refresh", t["accent_ink"], 14))
        self.install_pc_btn.setIcon(make_icon("download", t["accent_ink"], 14))
        self._refresh_profile_summary()
        self._update_scenario_dirty_label()
        self._style_excel_badge()
        self._style_update_badge()
        self._style_install_badge()

    def _on_tab_changed(self, idx: int) -> None:
        if not self._ui_ready:
            return
        if idx == 3:
            self.refresh_knowledge_panel()
        elif idx == self._app_tab_index:
            self.refresh_install_status()
        w = self.tabs.widget(idx)
        if w is not None:
            animate_fade_in(w, duration_ms=125, start_opacity=0.66)

    def _insert_template_token(self, token: str, btn: QPushButton) -> None:
        self.ed_template.insertPlainText(token)
        self.ed_template.setFocus()
        flash_button_confirm(btn, "Inserted", kind="ok", duration_ms=850, theme=self._theme)
        pulse_widget(self.ed_template, "ok", self._theme, duration_ms=360, radius=6.0)

    def reload(self) -> None:
        self._scenarios = self.db.list_scenarios()
        self.tabs.setTabText(0, f"Scenario Library ({len(self._scenarios)})")
        self._render_scenario_list()
        self._render_lookups()
        self._refresh_profile_summary()
        self.refresh_knowledge_panel()
        self.refresh_install_status()

    def refresh_knowledge_panel(self) -> None:
        ins = compute_sheet_insights(self.db)
        rules = self.db.list_learned_rules()
        active_cnt = sum(1 for r in rules if r.active)
        rev_pass = ins.reviewer_counts.get("Pass", 0)
        rev_work = ins.reviewer_counts.get("Needs work", 0)
        rev_fail = ins.reviewer_counts.get("Fail", 0)
        self.knowledge_stats_lbl.setText(
            f"Indexed Sheet Cases: {ins.total_rows} ({ins.unanalyzed_rows} new/unanalyzed)  |  "
            f"Reviewer: {rev_pass} Pass · {rev_work} Needs work · {rev_fail} Fail  |  "
            f"Active Learned Rules: {active_cnt}/{len(rules)}"
        )
        runs = self.db.list_feedback_runs(limit=1)
        if runs:
            r = runs[0]
            self.last_run_lbl.setText(
                f"Last AI Learning Run ({r.ran_at}): {r.rows_analyzed} row(s) -> "
                f"+{r.new_scenarios_applied} new scenario(s), {r.updated_scenarios_applied} refined, "
                f"+{r.rules_applied} QA rule(s), +{r.lookups_applied} lookup(s)."
            )
        else:
            self.last_run_lbl.setText(
                "No AI Learning run recorded yet — click 'Learn from Sheet with AI' to analyze your Backlog Cases."
            )

        self.rules_list.blockSignals(True)
        self.rules_list.clear()
        if not rules:
            empty_it = QListWidgetItem(
                "No approved learned QA rules yet. Run 'Learn from Sheet with AI' to extract lessons from reviewer feedback."
            )
            empty_it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.rules_list.addItem(empty_it)
        else:
            for rule in rules:
                label = f"[{rule.category}] {rule.title} — {rule.rule_text}"
                it = QListWidgetItem(label)
                it.setData(Qt.ItemDataRole.UserRole, rule.id)
                it.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                it.setCheckState(Qt.CheckState.Checked if rule.active else Qt.CheckState.Unchecked)
                if rule.source_summary:
                    it.setToolTip(f"Source: {rule.source_summary}\nCreated: {rule.created_at}")
                self.rules_list.addItem(it)
        self.rules_list.blockSignals(False)

    def _on_rule_item_toggled(self, item: QListWidgetItem) -> None:
        rule_id = item.data(Qt.ItemDataRole.UserRole)
        if rule_id is None:
            return
        active = item.checkState() == Qt.CheckState.Checked
        self.db.toggle_learned_rule(int(rule_id), active)
        self.refresh_knowledge_panel()
        state_lbl = "enabled" if active else "paused"
        self.toastRequested.emit(f"Learned QA rule {state_lbl} (saved to SQLite).", "ok")

    def _delete_selected_rule(self) -> None:
        it = self.rules_list.currentItem()
        if it is None:
            return
        rule_id = it.data(Qt.ItemDataRole.UserRole)
        if rule_id is None:
            return
        self.db.delete_learned_rule(int(rule_id))
        self.refresh_knowledge_panel()
        self.toastRequested.emit("Removed learned QA rule from SQLite.", "warn")

    def _refresh_profile_summary(self) -> None:
        clip_labels = {
            "tsv_only": "TSV Values Only (Preserves Excel Table Styles)",
            "tsv_single_line": "TSV Single-Line (Preserves Styles, Flat Newlines)",
            "html_and_tsv": "HTML Table + TSV (Legacy)",
        }
        clip_label = clip_labels.get(
            self.settings.clipboard_mode, "TSV Values Only (Preserves Excel Table Styles)"
        )
        self.summary_profile_lbl.setText(
            f"Team Member: {self.settings.team_member}\n"
            f"Default Shift: {self.settings.default_shift}\n"
            f"Clipboard: {clip_label}"
        )
        t = get_tokens(self._theme)
        cmd = (self.settings.ai_cli_command or "").strip()
        avail = CLIAIProvider(command=cmd).is_available() if self.settings.ai_mode == "cli" else False
        if avail:
            self.summary_ai_badge.setText("CLI Ready")
            self.summary_ai_badge.setStyleSheet(
                f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                f"border: 1px solid {t['accent_border']}; border-radius: 4px; "
                "padding: 2px 6px; font-size: 10.5px; font-weight: 600;"
            )
        else:
            self.summary_ai_badge.setText("Not Found")
            self.summary_ai_badge.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 4px; "
                "padding: 2px 6px; font-size: 10.5px; font-weight: 600;"
            )
        mem_status = "Sheet Memory ON" if self.settings.ai_use_sheet_memory else "Sheet Memory OFF"
        self.summary_ai_desc.setText(
            f"Command: {cmd or '(not set)'}\nQuick Case: AI Auto-Fill, AI Polish & {mem_status}"
        )

    def _apply_cli_preset(self, cmd_str: str, btn: QPushButton) -> None:
        self.ai_cli_input.setText(cmd_str)
        self._auto_save_settings()
        flash_button_confirm(btn, "Saved", kind="ok", duration_ms=950, theme=self._theme)
        pulse_widget(self.ai_cli_input, "ok", self._theme, duration_ms=360, radius=6.0)
        self._test_ai_cli()

    def _render_scenario_list(self) -> None:
        q = self.sc_filter.text().strip().lower()
        current_id = self._editing_scenario.id if self._editing_scenario else None
        self.sc_list.blockSignals(True)
        self.sc_list.clear()
        select_row = 0
        filtered: list[Scenario] = []
        for sc in self._scenarios:
            if q and q not in f"{sc.title} {sc.code} {sc.category}".lower():
                continue
            filtered.append(sc)
            it = QListWidgetItem(f"{sc.title}\n[{sc.category}]  {sc.code}")
            it.setData(Qt.ItemDataRole.UserRole, sc.id)
            self.sc_list.addItem(it)
            if current_id is not None and sc.id == current_id:
                select_row = len(filtered) - 1
        self.sc_list.blockSignals(False)
        if filtered:
            self.sc_list.setCurrentRow(select_row)
            self._load_scenario_to_editor(filtered[select_row])

    def _on_scenario_selected(self, row: int) -> None:
        if row < 0:
            return
        it = self.sc_list.item(row)
        if it is None:
            return
        sid = it.data(Qt.ItemDataRole.UserRole)
        sc = next((s for s in self._scenarios if s.id == sid), None)
        if sc:
            self._load_scenario_to_editor(sc)

    def _load_scenario_to_editor(self, sc: Scenario) -> None:
        self._loading_scenario = True
        self._editing_scenario = sc
        self.ed_title.setText(sc.title)
        self.ed_category.setCurrentText(sc.category)
        self.ed_state.setCurrentText(sc.default_case_state)
        self.ed_actions.setCurrentText(sc.default_actions_taken)
        self.ed_escalated.setCurrentText(normalize_escalated_to(sc.default_escalated_to))
        self.ed_stage.setCurrentText(sc.default_stage or "Resolved")
        self.ed_where.setCurrentText(sc.default_where_sits)
        self.ed_provider.setText(sc.default_provider)
        self.ed_summary.setText(sc.default_issue_summary)
        self.ed_summary.setCursorPosition(0)
        self.ed_reasoning.setText(sc.default_reasoning)
        self.ed_reasoning.setCursorPosition(0)
        self.ed_template.setPlainText(sc.response_template)
        self.ed_tip.setText(sc.runbook_tip)
        self.ed_tip.setCursorPosition(0)
        self.ed_why.setCurrentText(sc.default_why_unresolved)
        self.ed_priority.setCurrentText(sc.default_priority or "Normal")
        self.ed_money_chk.setChecked(sc.is_money_related)
        self.ed_next_action.setText(sc.default_next_action)
        self.ed_next_action.setCursorPosition(0)
        self._loading_scenario = False
        self._scenario_dirty = sc.id is None
        self._update_scenario_dirty_label()

    def _mark_scenario_dirty(self, *_args) -> None:
        if self._loading_scenario:
            return
        self._scenario_dirty = True
        self._update_scenario_dirty_label()

    def _update_scenario_dirty_label(self) -> None:
        if not hasattr(self, "scenario_dirty_lbl"):
            return
        t = get_tokens(self._theme)
        if self._scenario_dirty:
            self.scenario_dirty_lbl.setText("Unsaved edits")
            self.scenario_dirty_lbl.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 4px; "
                "padding: 2px 7px; font-size: 11px; font-weight: 600;"
            )
            self.scenario_dirty_lbl.show()
        else:
            self.scenario_dirty_lbl.setText("")
            self.scenario_dirty_lbl.hide()

    def _new_scenario(self) -> None:
        sc = Scenario(
            id=None,
            code="",
            title="New Custom Scenario",
            category="General",
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            response_template=(
                "Hello Team!\nThank you for reaching out.\n\n[Details]\n\n"
                "Please let us know if you need any further assistance!\nBest regards."
            ),
        )
        self._load_scenario_to_editor(sc)
        self.ed_title.setFocus()
        self.ed_title.selectAll()

    def _save_scenario(self) -> None:
        title = self.ed_title.text().strip()
        if not title:
            shake_widget(self.ed_title, amplitude=4.5, duration_ms=240)
            pulse_widget(self.ed_title, "warn", self._theme, duration_ms=420, radius=6.0)
            self.ed_title.setFocus()
            self.toastRequested.emit("Scenario title cannot be empty.", "warn")
            return
        base = self._editing_scenario or Scenario()
        base.title = title
        base.category = self.ed_category.currentText()
        base.default_case_state = self.ed_state.currentText()
        base.default_actions_taken = self.ed_actions.currentText()
        base.default_escalated_to = self.ed_escalated.currentText().strip()
        base.default_stage = self.ed_stage.currentText()
        base.default_where_sits = self.ed_where.currentText()
        base.default_provider = self.ed_provider.text().strip()
        base.default_issue_summary = self.ed_summary.text().strip()
        base.default_reasoning = self.ed_reasoning.text().strip()
        base.response_template = self.ed_template.toPlainText().strip()
        base.runbook_tip = self.ed_tip.text().strip()
        base.default_why_unresolved = self.ed_why.currentText().strip()
        base.default_priority = self.ed_priority.currentText()
        base.is_money_related = self.ed_money_chk.isChecked()
        base.default_next_action = self.ed_next_action.text().strip()

        saved = self.db.save_scenario(base)
        self._editing_scenario = saved
        self._scenario_dirty = False
        self._update_scenario_dirty_label()
        self.reload()
        self.scenariosUpdated.emit()
        flash_button_confirm(
            self.save_scenario_btn, "Saved!", kind="ok", duration_ms=1250, theme=self._theme
        )
        pulse_widget(self.ed_title, "ok", self._theme, duration_ms=380, radius=6.0)
        self.toastRequested.emit(f"Saved scenario '{saved.title}'.", "ok")

    def _duplicate_scenario(self) -> None:
        if not self._editing_scenario:
            return
        d = self._editing_scenario.to_dict()
        d["code"] = ""
        d["title"] = f"{self._editing_scenario.title} (Copy)"
        dup = Scenario.from_dict(d)
        dup.id = None
        saved = self.db.save_scenario(dup)
        self._editing_scenario = saved
        self.reload()
        self.scenariosUpdated.emit()
        flash_button_confirm(
            self.dup_scenario_btn, "Duplicated", kind="ok", duration_ms=1100, theme=self._theme
        )
        self.toastRequested.emit(f"Duplicated scenario '{saved.title}'.", "ok")

    def _delete_scenario(self) -> None:
        if not self._editing_scenario or self._editing_scenario.id is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Scenario",
            f"Delete scenario '{self._editing_scenario.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.db.delete_scenario(self._editing_scenario.id)
            self._editing_scenario = None
            self.reload()
            self.scenariosUpdated.emit()
            self.toastRequested.emit("Scenario deleted.", "warn")

    def _import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Scenarios JSON", "", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                count = self.db.import_scenarios_json(f.read())
            self.reload()
            self.scenariosUpdated.emit()
            self.toastRequested.emit(f"Imported {count} scenario(s) from JSON.", "ok")
        except Exception as exc:
            self.toastRequested.emit(f"Import failed: {exc}", "error")

    def _export_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Scenarios Backup", "gv_scenarios_backup.json", "JSON Files (*.json)"
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.db.export_scenarios_json())
        self.toastRequested.emit("Exported scenario library backup to JSON.", "ok")

    # ── Lookups ──

    def _render_lookups(self) -> None:
        self.op_list.clear()
        self.op_list.addItems(self.db.list_lookup_items("operator"))
        self.pr_list.clear()
        self.pr_list.addItems(self.db.list_lookup_items("provider"))

    def _add_lookup(
        self,
        kind: str,
        inp: QLineEdit,
        btn: QPushButton | None = None,
        lw: QListWidget | None = None,
    ) -> None:
        val = inp.text().strip()
        if not val:
            shake_widget(inp, amplitude=4.0, duration_ms=220)
            pulse_widget(inp, "warn", self._theme, duration_ms=360, radius=6.0)
            inp.setFocus()
            return
        self.db.add_lookup_item(kind, val)
        inp.clear()
        self._render_lookups()
        self.scenariosUpdated.emit()
        if btn is not None:
            flash_button_confirm(btn, "Added", kind="ok", duration_ms=1000, theme=self._theme)
        if lw is not None:
            pulse_widget(lw, "ok", self._theme, duration_ms=380, radius=6.0)
        self.toastRequested.emit(f"Added {kind}: {val}", "ok")

    def _remove_lookup(self, kind: str, lw: QListWidget) -> None:
        it = lw.currentItem()
        if not it:
            return
        self.db.delete_lookup_item(kind, it.text())
        self._render_lookups()
        self.scenariosUpdated.emit()
        self.toastRequested.emit(f"Removed {kind}: {it.text()}", "warn")

    # ── Profile & AI Settings ──

    def _browse_watch_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Watch Folder for Backlog Cases", self.prof_watch_dir.text().strip()
        )
        if chosen:
            self.prof_watch_dir.setText(chosen)
            self._auto_save_settings()

    def sync_shift_from_sidebar(self, shift: str) -> None:
        """Update shift combo from sidebar toggle without triggering a redundant save loop."""
        self._loading_settings = True
        self.prof_shift.setCurrentText(shift)
        self._loading_settings = False
        self._refresh_profile_summary()

    def _collect_and_persist_settings(self) -> None:
        self.settings.team_member = self.prof_member.text().strip() or "Murilo Santos"
        self.settings.default_shift = self.prof_shift.currentText()
        self.settings.clipboard_mode = str(self.prof_clip_mode.currentData() or "tsv_only")
        self.settings.include_optional_on_copy = self.prof_inc_opt.isChecked()
        self.settings.sheet_watch_dir = self.prof_watch_dir.text().strip() or self.settings.sheet_watch_dir
        self.settings.ai_mode = str(self.ai_mode_combo.currentData() or "cli")
        self.settings.ai_cli_command = self.ai_cli_input.text().strip()
        self.settings.ai_api_endpoint = self.ai_endpoint_input.text().strip()
        self.settings.ai_api_model = self.ai_model_input.text().strip()
        self.settings.ai_use_sheet_memory = self.ai_sheet_memory_chk.isChecked()
        self.settings.ai_notify_sheet_learning = self.ai_notify_learning_chk.isChecked()
        self.settings.excel_client_id = self.excel_client_id_input.text().strip()
        self.settings.excel_tenant_id = self.excel_tenant_combo.currentText().strip() or "common"
        self.settings.excel_share_url = self.excel_url_input.text().strip()
        self.settings.excel_sheet_name = self.excel_sheet_input.text().strip()
        self.settings.excel_poll_enabled = self.excel_poll_chk.isChecked()
        self.settings.excel_poll_interval_sec = int(self.excel_interval_combo.currentData() or 30)
        self.settings.auto_check_updates = self.auto_update_chk.isChecked()

        self.db.save_settings(self.settings)
        self._refresh_profile_summary()
        self.settingsUpdated.emit(self.settings)

    def _auto_save_settings(self, *_args) -> None:
        if self._loading_settings or not self._ui_ready:
            return
        self._collect_and_persist_settings()

    def _on_excel_signin_clicked(self) -> None:
        self._collect_and_persist_settings()
        self.excelSignInRequested.emit()

    def _on_excel_sync_clicked(self) -> None:
        self._collect_and_persist_settings()
        self.excelSyncNowRequested.emit()

    def _style_excel_badge(self) -> None:
        if not hasattr(self, "excel_conn_badge"):
            return
        t = get_tokens(self._theme)
        connected = bool(getattr(self, "_excel_connected", False))
        if connected:
            self.excel_conn_badge.setStyleSheet(
                f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                f"border: 1px solid {t['accent_border']}; border-radius: 5px; "
                "padding: 3px 8px; font-size: 11px; font-weight: 600;"
            )
        else:
            self.excel_conn_badge.setStyleSheet(
                f"background-color: {t['control']}; color: {t['muted']}; "
                f"border: 1px solid {t['border']}; border-radius: 5px; "
                "padding: 3px 8px; font-size: 11px;"
            )

    def set_excel_connection_state(
        self,
        connected: bool,
        account_email: str = "",
        *,
        status_text: str = "",
        kind: str = "info",
    ) -> None:
        self._excel_connected = connected
        self.excel_conn_badge.setText(
            f"Connected: {account_email}" if connected and account_email else ("Connected" if connected else "Disconnected")
        )
        self._style_excel_badge()
        self.excel_signin_btn.setText("Switch Microsoft Account" if connected else "Sign in with Microsoft")
        self.excel_sync_now_btn.setEnabled(connected)
        self.excel_signout_btn.setVisible(connected)
        if status_text:
            t = get_tokens(self._theme)
            col = (
                t["crimson"]
                if kind == "error"
                else (t["amber"] if kind == "warn" else (t["accent"] if kind == "ok" else t["muted"]))
            )
            self.excel_status_lbl.setStyleSheet(f"color: {col}; font-size: 11.5px;")
            self.excel_status_lbl.setText(status_text)

    def set_excel_syncing(self, syncing: bool) -> None:
        self.excel_sync_now_btn.setEnabled(not syncing and bool(getattr(self, "_excel_connected", False)))
        self.excel_sync_now_btn.setText("Syncing..." if syncing else "Sync Now")

    def open_excel_tab(self) -> None:
        if self.tabs.isTabVisible(self._excel_tab_index):
            self.tabs.setCurrentIndex(self._excel_tab_index)

    def open_app_updates_tab(self) -> None:
        self.tabs.setCurrentIndex(self._app_tab_index)
        self.refresh_install_status()

    def _style_update_badge(self) -> None:
        if not hasattr(self, "update_status_badge"):
            return
        t = get_tokens(self._theme)
        info = self._latest_update_info
        if self._update_checking:
            bg, fg, bd = t["sky_bg"], t["sky"], t["sky_border"]
        elif info is None:
            bg, fg, bd = t["control"], t["muted"], t["border"]
        elif not info.ok:
            bg, fg, bd = t["crimson_bg"], t["crimson"], t["crimson_border"]
        elif info.update_available:
            bg, fg, bd = t["amber_bg"], t["amber"], t["amber_border"]
        else:
            bg, fg, bd = t["accent_tint"], t["accent"], t["accent_border"]
        self.update_status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 5px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )

    def _style_install_badge(self) -> None:
        if not hasattr(self, "install_status_badge"):
            return
        t = get_tokens(self._theme)
        st = self._install_status
        if st is not None and st.installed:
            bg, fg, bd = t["accent_tint"], t["accent"], t["accent_border"]
        else:
            bg, fg, bd = t["amber_bg"], t["amber"], t["amber_border"]
        self.install_status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 5px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )

    def set_update_checking(self, checking: bool) -> None:
        self._update_checking = checking
        self.check_updates_btn.setEnabled(not checking)
        self.check_updates_btn.setText("Scanning..." if checking else "Check for Updates Now")
        if checking:
            self.update_status_badge.setText("Scanning...")
            self.update_detail_lbl.setText(f"Scanning github.com/{GITHUB_REPO}/releases/latest...")
        self._style_update_badge()

    def set_update_info(self, info: UpdateInfo | None) -> None:
        self._update_checking = False
        self._latest_update_info = info
        self.check_updates_btn.setEnabled(True)
        self.check_updates_btn.setText("Check for Updates Now")
        if info is None:
            self.update_status_badge.setText(f"v{APP_VERSION}")
            self.update_detail_lbl.setText(
                f"Installed version: v{APP_VERSION}  ·  Click 'Check for Updates Now' to scan GitHub Releases."
            )
            self.open_update_btn.setText("View Release && Install...")
        elif not info.ok:
            self.update_status_badge.setText("Check Failed")
            self.update_detail_lbl.setText(f"{info.error} (checked at {info.checked_at})")
            self.open_update_btn.setText("View Release && Install...")
        elif info.update_available:
            self.update_status_badge.setText(f"Update v{info.latest_version} Ready")
            pub = f" · published {info.published_at}" if info.published_at else ""
            self.update_detail_lbl.setText(
                f"New release v{info.latest_version} available (installed: v{info.current_version}{pub})."
            )
            self.open_update_btn.setText(f"Install Update v{info.latest_version}...")
        else:
            self.update_status_badge.setText(f"Up to Date (v{info.current_version})")
            self.update_detail_lbl.setText(
                f"You are running the latest version v{info.current_version} (checked at {info.checked_at})."
            )
            self.open_update_btn.setText("View Latest Release...")
        self._style_update_badge()

    def refresh_install_status(self, status: InstallStatus | None = None) -> None:
        st = status or get_install_status()
        self._install_status = st
        if st.installed:
            badge_txt = (
                "Installed (Standalone App)"
                if st.mode == "standalone"
                else "Installed (Local App)"
            )
            self.install_status_badge.setText(badge_txt)
            self.install_pc_btn.setText("Reinstall / Refresh App Shortcuts")
            self.uninstall_pc_btn.setEnabled(True)
        else:
            self.install_status_badge.setText("Not Installed (Portable)")
            self.install_pc_btn.setText("Install App on This PC")
            self.uninstall_pc_btn.setEnabled(False)

        self.install_desktop_chk.setChecked(st.desktop_shortcut_exists or not st.installed)
        desk_txt = "Yes" if st.desktop_shortcut_exists else "No"
        run_txt = (
            "Running from installed app path"
            if st.running_from_installed
            else ("Running standalone portable binary" if st.is_frozen else "Running from local source checkout")
        )
        self.install_detail_lbl.setText(
            f"Status: {run_txt}\n"
            f"App Directory: {st.install_dir}\n"
            f"Menu Shortcut: {st.menu_shortcut_path}  |  Desktop Shortcut: {desk_txt}\n"
            f"User Data (preserved): {DATA_DIR}"
        )
        self._style_install_badge()

    def _save_profile_settings(self) -> None:
        self._collect_and_persist_settings()
        flash_button_confirm(
            self.save_prof_btn, "Settings Saved", kind="ok", duration_ms=1250, theme=self._theme
        )
        flash_button_confirm(
            self.save_ai_btn, "Preferences Saved", kind="ok", duration_ms=1250, theme=self._theme
        )
        flash_button_confirm(
            self.save_excel_btn, "Excel Settings Saved", kind="ok", duration_ms=1250, theme=self._theme
        )
        self.toastRequested.emit("Settings permanently saved to SQLite.", "ok")

    def _test_ai_cli(self) -> None:
        cmd = self.ai_cli_input.text().strip()
        provider = CLIAIProvider(command=cmd)
        if provider.is_available():
            self.ai_cli_status.setText(f"FOUND: '{cmd}' is installed and ready on PATH.")
            self.ai_cli_status.setStyleSheet("color: #10B981; font-size: 12px;")
            flash_button_confirm(
                self.test_cli_btn, "CLI Found", kind="ok", duration_ms=1200, theme=self._theme
            )
            pulse_widget(self.ai_cli_input, "ok", self._theme, duration_ms=400, radius=6.0)
        else:
            self.ai_cli_status.setText(
                f"NOT FOUND: '{cmd}' is not currently installed on PATH (v2 ready)."
            )
            self.ai_cli_status.setStyleSheet("color: #E5A93C; font-size: 12px;")
            flash_button_confirm(
                self.test_cli_btn, "Not Found", kind="warn", duration_ms=1200, theme=self._theme
            )
            pulse_widget(self.ai_cli_input, "warn", self._theme, duration_ms=400, radius=6.0)
