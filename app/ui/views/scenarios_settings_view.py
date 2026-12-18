"""Tela 4 — Scenarios Manager & Settings (faithful to Stitch scenarios-settings.png)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import (
    ACTIONS_TAKEN_OPTIONS,
    CASE_STATES,
    ESCALATED_TO_OPTIONS,
    PRIORITIES,
    SHIFTS,
    SITUATION_STAGES,
    WHERE_ISSUE_SITS_OPTIONS,
    WHY_UNRESOLVED_OPTIONS,
)
from app.db.database import Database
from app.db.models import AppSettings, Scenario
from app.services.ai.cli_provider import CLIAIProvider
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens


class ScenariosSettingsView(QWidget):
    """CRUD Scenario Editor + Operators/Providers + Profile/Clipboard + AI Connector (v2 Ready)."""

    scenariosUpdated = Signal()
    settingsUpdated = Signal(AppSettings)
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
        self._ui_ready = False

        self._build_ui()
        self.reload()
        self._ui_ready = True

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        t_lbl = QLabel("Scenarios & Settings")
        t_lbl.setProperty("role", "pageTitle")
        hdr.addWidget(t_lbl)
        hdr.addStretch()

        import_btn = QPushButton("Import JSON")
        import_btn.clicked.connect(self._import_json)
        export_btn = QPushButton("Export Backup")
        export_btn.clicked.connect(self._export_json)
        hdr.addWidget(import_btn)
        hdr.addWidget(export_btn)
        root.addLayout(hdr)

        self.tabs = QTabWidget()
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

    def _build_scenarios_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 0, 0)
        outer.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        outer.addWidget(splitter, 1)

        # Left List (~33%)
        left = QFrame()
        left.setProperty("panel", True)
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(10, 10, 10, 10)
        left_l.setSpacing(8)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)
        self.sc_filter = QLineEdit()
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
        self.sc_list.setWordWrap(True)
        self.sc_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sc_list.currentRowChanged.connect(self._on_scenario_selected)
        left_l.addWidget(self.sc_list, 1)
        splitter.addWidget(left)

        # Right Editor (~67%) inside ScrollArea
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right = QFrame()
        right.setProperty("panel", True)
        r_l = QVBoxLayout(right)
        r_l.setContentsMargins(14, 14, 14, 14)
        r_l.setSpacing(8)

        meta_grid = QGridLayout()
        meta_grid.setHorizontalSpacing(10)
        meta_grid.setVerticalSpacing(6)

        meta_grid.addWidget(self._lbl("SCENARIO TITLE"), 0, 0, 1, 2)
        meta_grid.addWidget(self._lbl("CATEGORY"), 0, 2)

        self.ed_title = QLineEdit()
        self.ed_category = QComboBox()
        self.ed_category.addItems(["Round", "Launch", "Fraud", "Escalation", "General"])

        meta_grid.addWidget(self.ed_title, 1, 0, 1, 2)
        meta_grid.addWidget(self.ed_category, 1, 2)

        meta_grid.addWidget(self._lbl("DEFAULT CASE STATE"), 2, 0)
        meta_grid.addWidget(self._lbl("DEFAULT ACTIONS TAKEN"), 2, 1)
        meta_grid.addWidget(self._lbl("DEFAULT ESCALATED TO"), 2, 2)

        self.ed_state = QComboBox()
        self.ed_state.addItems(CASE_STATES)
        self.ed_actions = QComboBox()
        self.ed_actions.addItems(ACTIONS_TAKEN_OPTIONS)
        self.ed_escalated = QComboBox()
        self.ed_escalated.setEditable(True)
        self.ed_escalated.addItems(ESCALATED_TO_OPTIONS)

        meta_grid.addWidget(self.ed_state, 3, 0)
        meta_grid.addWidget(self.ed_actions, 3, 1)
        meta_grid.addWidget(self.ed_escalated, 3, 2)

        meta_grid.addWidget(self._lbl("DEFAULT COLUMN O STAGE"), 4, 0)
        meta_grid.addWidget(self._lbl("WHERE ISSUE SITS"), 4, 1)
        meta_grid.addWidget(self._lbl("DEFAULT PROVIDER"), 4, 2)

        self.ed_stage = QComboBox()
        self.ed_stage.addItems([v for _, v in SITUATION_STAGES])
        self.ed_where = QComboBox()
        self.ed_where.addItems(WHERE_ISSUE_SITS_OPTIONS)
        self.ed_provider = QLineEdit()
        self.ed_provider.setPlaceholderText("e.g. Evolution")

        meta_grid.addWidget(self.ed_stage, 5, 0)
        meta_grid.addWidget(self.ed_where, 5, 1)
        meta_grid.addWidget(self.ed_provider, 5, 2)

        r_l.addLayout(meta_grid)

        r_l.addWidget(self._lbl("DEFAULT ISSUE SUMMARY"))
        self.ed_summary = QLineEdit()
        r_l.addWidget(self.ed_summary)

        r_l.addWidget(self._lbl("DEFAULT REASONING"))
        self.ed_reasoning = QLineEdit()
        r_l.addWidget(self.ed_reasoning)

        # Variable insertion chips
        r_l.addWidget(self._lbl("STANDARDIZED RESPONSE TEMPLATE (COLUMN L)"))
        chips_row = QHBoxLayout()
        chips_row.setSpacing(4)
        for tok in ("[Player ID]", "[Round ID]", "[Game]", "[Time UTC]", "[Amount]", "[Region]"):
            btn = QPushButton(f"+ {tok}")
            btn.setProperty("chip", True)
            btn.clicked.connect(
                lambda checked, t=tok, b=btn: self._insert_template_token(t, b)
            )
            chips_row.addWidget(btn)
        chips_row.addStretch()
        r_l.addLayout(chips_row)

        self.ed_template = QPlainTextEdit()
        self.ed_template.setProperty("mono", True)
        self.ed_template.setMinimumHeight(150)
        r_l.addWidget(self.ed_template)

        r_l.addWidget(self._lbl("QA / RUNBOOK TIP SHOWN ON SELECTION"))
        self.ed_tip = QLineEdit()
        r_l.addWidget(self.ed_tip)

        # Follow-up defaults row
        fu_grid = QGridLayout()
        fu_grid.setHorizontalSpacing(10)
        fu_grid.setVerticalSpacing(4)
        fu_grid.addWidget(self._lbl("DEFAULT WHY UNRESOLVED"), 0, 0)
        fu_grid.addWidget(self._lbl("DEFAULT PRIORITY"), 0, 1)
        fu_grid.addWidget(self._lbl("FLAGS"), 0, 2)

        self.ed_why = QComboBox()
        self.ed_why.setEditable(True)
        self.ed_why.addItems([""] + WHY_UNRESOLVED_OPTIONS)
        self.ed_priority = QComboBox()
        self.ed_priority.addItems(PRIORITIES)
        self.ed_money_chk = QCheckBox("Money / Balance Case")

        fu_grid.addWidget(self.ed_why, 1, 0)
        fu_grid.addWidget(self.ed_priority, 1, 1)
        fu_grid.addWidget(self.ed_money_chk, 1, 2)
        r_l.addLayout(fu_grid)

        r_l.addWidget(self._lbl("DEFAULT NEXT ACTION (IF OPEN)"))
        self.ed_next_action = QLineEdit()
        r_l.addWidget(self.ed_next_action)

        # Action Row
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.dup_scenario_btn = QPushButton("Duplicate")
        self.dup_scenario_btn.clicked.connect(self._duplicate_scenario)
        del_btn = QPushButton("Delete")
        del_btn.setProperty("variant", "danger")
        del_btn.clicked.connect(self._delete_scenario)
        self.save_scenario_btn = QPushButton("Save Scenario Changes")
        self.save_scenario_btn.setProperty("variant", "primary")
        self.save_scenario_btn.setMinimumHeight(34)
        self.save_scenario_btn.clicked.connect(self._save_scenario)

        act_row.addWidget(self.dup_scenario_btn)
        act_row.addWidget(del_btn)
        act_row.addStretch()
        act_row.addWidget(self.save_scenario_btn)
        r_l.addLayout(act_row)

        # Bottom summary cards matching Stitch scenarios-settings.png
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        prof_card = QFrame()
        prof_card.setProperty("panel", True)
        pc_l = QVBoxLayout(prof_card)
        pc_l.setContentsMargins(12, 10, 12, 10)
        pc_l.setSpacing(4)
        pc_title = QLabel("Profile & Excel Clipboard")
        pc_title.setStyleSheet("font-weight: 600;")
        self.summary_profile_lbl = QLabel("")
        self.summary_profile_lbl.setProperty("mono", True)
        self.summary_profile_lbl.setProperty("role", "hint")
        self.summary_profile_lbl.setWordWrap(True)
        pc_l.addWidget(pc_title)
        pc_l.addWidget(self.summary_profile_lbl)

        ai_card = QFrame()
        ai_card.setProperty("panel", True)
        ac_l = QVBoxLayout(ai_card)
        ac_l.setContentsMargins(12, 10, 12, 10)
        ac_l.setSpacing(4)
        ac_hdr = QHBoxLayout()
        ac_t = QLabel("AI Connector (agy / CLI)")
        ac_t.setStyleSheet("font-weight: 600;")
        self.summary_ai_badge = QLabel("CLI")
        ac_cfg = QPushButton("Configure")
        ac_cfg.setProperty("chip", True)
        ac_cfg.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        ac_hdr.addWidget(ac_t)
        ac_hdr.addWidget(self.summary_ai_badge)
        ac_hdr.addStretch()
        ac_hdr.addWidget(ac_cfg)
        self.summary_ai_desc = QLabel("")
        self.summary_ai_desc.setProperty("mono", True)
        self.summary_ai_desc.setProperty("role", "hint")
        self.summary_ai_desc.setWordWrap(True)
        ac_l.addLayout(ac_hdr)
        ac_l.addWidget(self.summary_ai_desc)

        cards_row.addWidget(prof_card, 1)
        cards_row.addWidget(ai_card, 1)
        r_l.addLayout(cards_row)

        right_scroll.setWidget(right)
        splitter.addWidget(right_scroll)
        splitter.setSizes([320, 720])
        return tab

    def _build_lookups_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(14)

        # Operators pane
        op_panel = QFrame()
        op_panel.setProperty("panel", True)
        op_l = QVBoxLayout(op_panel)
        op_l.setContentsMargins(14, 14, 14, 14)
        op_l.setSpacing(8)
        op_l.addWidget(self._lbl("NORMALIZED OPERATORS / CUSTOMERS"))
        op_add_row = QHBoxLayout()
        self.new_op_input = QLineEdit()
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
        op_l.addWidget(self.op_list, 1)
        op_del = QPushButton("Remove Selected Operator")
        op_del.setProperty("variant", "danger")
        op_del.clicked.connect(lambda: self._remove_lookup("operator", self.op_list))
        op_l.addWidget(op_del)

        # Providers pane
        pr_panel = QFrame()
        pr_panel.setProperty("panel", True)
        pr_l = QVBoxLayout(pr_panel)
        pr_l.setContentsMargins(14, 14, 14, 14)
        pr_l.setSpacing(8)
        pr_l.addWidget(self._lbl("NORMALIZED PROVIDERS"))
        pr_add_row = QHBoxLayout()
        self.new_pr_input = QLineEdit()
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
        pr_l.addWidget(self.pr_list, 1)
        pr_del = QPushButton("Remove Selected Provider")
        pr_del.setProperty("variant", "danger")
        pr_del.clicked.connect(lambda: self._remove_lookup("provider", self.pr_list))
        pr_l.addWidget(pr_del)

        layout.addWidget(op_panel, 1)
        layout.addWidget(pr_panel, 1)
        return tab

    def _build_profile_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 0, 0)

        card = QFrame()
        card.setProperty("panel", True)
        card.setMaximumWidth(640)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(10)

        cl.addWidget(self._lbl("DEFAULT TEAM MEMBER (EXCEL COLUMN D)"))
        self.prof_member = QLineEdit(self.settings.team_member)
        cl.addWidget(self.prof_member)

        cl.addWidget(self._lbl("DEFAULT SHIFT (EXCEL COLUMN C)"))
        self.prof_shift = QComboBox()
        self.prof_shift.addItems(SHIFTS)
        self.prof_shift.setCurrentText(self.settings.default_shift)
        cl.addWidget(self.prof_shift)

        cl.addWidget(self._lbl("EXCEL ONLINE CLIPBOARD FORMAT"))
        self.prof_clip_mode = QComboBox()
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
        cl.addWidget(self.prof_clip_mode)

        self.prof_inc_opt = QCheckBox("Include Optional Technical Columns (Q-Z) by default when copying")
        self.prof_inc_opt.setChecked(self.settings.include_optional_on_copy)
        cl.addWidget(self.prof_inc_opt)

        cl.addWidget(self._lbl("WATCH FOLDER — READ-ONLY SHEET SYNC (.XLSX / .CSV)"))
        wf_row = QHBoxLayout()
        wf_row.setSpacing(6)
        self.prof_watch_dir = QLineEdit(self.settings.sheet_watch_dir)
        self.prof_watch_dir.setProperty("mono", True)
        self.prof_watch_dir.setPlaceholderText("Path to folder watched for Backlog Cases .xlsx / .csv")
        wf_browse = QPushButton("Browse...")
        wf_browse.clicked.connect(self._browse_watch_dir)
        wf_row.addWidget(self.prof_watch_dir, 1)
        wf_row.addWidget(wf_browse)
        cl.addLayout(wf_row)

        wf_hint = QLabel(
            "Drop an exported Backlog Cases .xlsx or .csv file into this folder to auto-sync the read-only Sheet View without modifying the original spreadsheet."
        )
        wf_hint.setWordWrap(True)
        wf_hint.setProperty("role", "hint")
        cl.addWidget(wf_hint)

        self.save_prof_btn = QPushButton("Save Profile & Clipboard Settings")
        self.save_prof_btn.setProperty("variant", "primary")
        self.save_prof_btn.setMinimumHeight(34)
        self.save_prof_btn.clicked.connect(self._save_profile_settings)
        cl.addWidget(self.save_prof_btn)

        outer.addWidget(card)
        outer.addStretch()
        return tab

    def _build_ai_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 10, 0, 0)

        card = QFrame()
        card.setProperty("panel", True)
        card.setMaximumWidth(680)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(10)

        title = QLabel("AI Connector (Antigravity CLI & Subprocess Tools)")
        title.setProperty("role", "pageTitle")
        cl.addWidget(title)

        desc = QLabel(
            "Powers Quick Case 'AI Auto-Fill' (extracting Ticket ID, Operator, Player/Round ID, Game & Scenario "
            "from raw Teams messages) and 'AI Polish' (guardrail-safe formal reply editing). "
            "Native print-mode & JSON schema support is built-in for Antigravity CLI (agy)."
        )
        desc.setWordWrap(True)
        desc.setProperty("role", "pageSubtitle")
        cl.addWidget(desc)

        cl.addWidget(self._lbl("CONNECTOR MODE"))
        self.ai_mode_combo = QComboBox()
        self.ai_mode_combo.addItem("CLI Subprocess (agy / gemini / claude / ollama)", "cli")
        self.ai_mode_combo.addItem("HTTP API (v2 placeholder)", "api")
        idx = self.ai_mode_combo.findData(self.settings.ai_mode)
        if idx >= 0:
            self.ai_mode_combo.setCurrentIndex(idx)
        cl.addWidget(self.ai_mode_combo)

        cl.addWidget(self._lbl("QUICK CLI PRESETS"))
        preset_row = QHBoxLayout()
        preset_row.setSpacing(5)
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
        preset_row.addStretch()
        cl.addLayout(preset_row)

        cl.addWidget(self._lbl("CLI COMMAND (WHEN MODE = CLI)"))
        cli_row = QHBoxLayout()
        self.ai_cli_input = QLineEdit(self.settings.ai_cli_command)
        self.ai_cli_input.setProperty("mono", True)
        self.ai_cli_input.setPlaceholderText("e.g. agy --model gemini-4-hydrogen-low")
        self.test_cli_btn = QPushButton("Test CLI on PATH")
        self.test_cli_btn.clicked.connect(self._test_ai_cli)
        cli_row.addWidget(self.ai_cli_input, 1)
        cli_row.addWidget(self.test_cli_btn)
        cl.addLayout(cli_row)

        self.ai_cli_status = QLabel("")
        self.ai_cli_status.setProperty("mono", True)
        self.ai_cli_status.setProperty("role", "hint")
        cl.addWidget(self.ai_cli_status)

        cl.addWidget(self._lbl("HTTP API ENDPOINT & MODEL (WHEN MODE = API)"))
        self.ai_endpoint_input = QLineEdit(self.settings.ai_api_endpoint)
        self.ai_endpoint_input.setProperty("mono", True)
        self.ai_endpoint_input.setPlaceholderText("https://generativelanguage.googleapis.com/...")
        self.ai_model_input = QLineEdit(self.settings.ai_api_model)
        self.ai_model_input.setProperty("mono", True)
        self.ai_model_input.setPlaceholderText("gemini-4-hydrogen-low")
        cl.addWidget(self.ai_endpoint_input)
        cl.addWidget(self.ai_model_input)

        self.save_ai_btn = QPushButton("Save AI Connector Preferences")
        self.save_ai_btn.setProperty("variant", "primary")
        self.save_ai_btn.setMinimumHeight(34)
        self.save_ai_btn.clicked.connect(self._save_profile_settings)
        cl.addWidget(self.save_ai_btn)

        outer.addWidget(card)
        outer.addStretch()
        return tab

    @staticmethod
    def _lbl(text: str) -> QLabel:
        l = QLabel(text)
        l.setProperty("role", "fieldLabel")
        return l

    # ── Logic ──────────────────────────────────────────────────────────────

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self._refresh_profile_summary()

    def _on_tab_changed(self, idx: int) -> None:
        if self._ui_ready:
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
        self.summary_ai_desc.setText(
            f"Command: {cmd or '(not set)'}\nQuick Case: AI Auto-Fill & AI Polish active"
        )

    def _apply_cli_preset(self, cmd_str: str, btn: QPushButton) -> None:
        self.ai_cli_input.setText(cmd_str)
        flash_button_confirm(btn, "Selected", kind="ok", duration_ms=900, theme=self._theme)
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
        self._editing_scenario = sc
        self.ed_title.setText(sc.title)
        self.ed_category.setCurrentText(sc.category)
        self.ed_state.setCurrentText(sc.default_case_state)
        self.ed_actions.setCurrentText(sc.default_actions_taken)
        self.ed_escalated.setCurrentText(sc.default_escalated_to)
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

    def _new_scenario(self) -> None:
        sc = Scenario(
            id=None,
            code="",
            title="New Custom Scenario",
            category="General",
            default_case_state="Closed",
            default_actions_taken="Solved by me",
            response_template=(
                "Hello, Team,\n\nThank you for reaching out.\n\n[Details]\n\n"
                "Please let us know if you need any further assistance!\n\nBest regards."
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

    def _save_profile_settings(self) -> None:
        self.settings.team_member = self.prof_member.text().strip() or "Murilo Santos"
        self.settings.default_shift = self.prof_shift.currentText()
        self.settings.clipboard_mode = str(self.prof_clip_mode.currentData() or "tsv_only")
        self.settings.include_optional_on_copy = self.prof_inc_opt.isChecked()
        self.settings.sheet_watch_dir = self.prof_watch_dir.text().strip() or self.settings.sheet_watch_dir
        self.settings.ai_mode = str(self.ai_mode_combo.currentData() or "cli")
        self.settings.ai_cli_command = self.ai_cli_input.text().strip()
        self.settings.ai_api_endpoint = self.ai_endpoint_input.text().strip()
        self.settings.ai_api_model = self.ai_model_input.text().strip()

        self.db.save_settings(self.settings)
        self._refresh_profile_summary()
        self.settingsUpdated.emit(self.settings)
        flash_button_confirm(
            self.save_prof_btn, "Settings Saved", kind="ok", duration_ms=1250, theme=self._theme
        )
        flash_button_confirm(
            self.save_ai_btn, "Preferences Saved", kind="ok", duration_ms=1250, theme=self._theme
        )
        self.toastRequested.emit("Settings saved.", "ok")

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
