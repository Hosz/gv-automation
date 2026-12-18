"""Tela 1 — Quick Case Workspace (faithful to Stitch quick-case.png)."""

from __future__ import annotations

import re
from typing import Any

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.config import (
    ACTIONS_TAKEN_OPTIONS,
    CASE_STATES,
    ESCALATED_TO_OPTIONS,
    NEXT_ACTION_PRESETS,
    OPEN_CASE_STATES,
    OWNER_OPTIONS,
    PRIORITIES,
    RECORDED_OPTIONS,
    SITUATION_STAGES,
    TICKET_PREFIXES,
    WHERE_ISSUE_SITS_OPTIONS,
    WHY_UNRESOLVED_OPTIONS,
    YES_NO_NA_OPTIONS,
    YES_NO_OPTIONS,
    normalize_escalated_to,
)
from app.db.database import Database
from app.db.models import AppSettings, CaseRecord, Scenario, SheetCaseRow
from app.services.ai.base import AIProvider, AIResponse
from app.services.ai.tasks import build_polish_reply_request
from app.services.ai.worker import AIWorker, create_ai_provider
from app.services.clipboard_excel import (
    build_excel_followup_rows,
    build_excel_main_rows,
    copy_plain_text,
    copy_rows_to_clipboard,
)
from app.services.guardrails import evaluate_case_guardrails
from app.services.handover import generate_escalation_template
from app.services.sheet_sync import SheetSnapshot
from app.services.template_engine import (
    build_column_o_situation,
    current_hhmm_brt,
    current_last_updated_brt,
    current_shift_date_str,
    extract_placeholders,
    render_template,
)
from app.ui.icons import make_icon
from app.ui.motion import (
    animate_collapsible,
    flash_button_confirm,
    pulse_widget,
    set_button_base_icon,
    set_button_base_text,
    shake_widget,
)
from app.ui.theme import get_tokens
from app.ui.widgets.ai_extract_dialog import AIExtractDialog
from app.ui.widgets.escalation_dialog import EscalationDialog
from app.ui.widgets.flow_layout import (
    FlowLayout,
    SplitFlowLayout,
    make_flow_group,
    make_inline_group,
)
from app.ui.widgets.guardrail_banner import GuardrailBanner
from app.ui.widgets.variable_bar import VariableBar

_CATEGORY_COLORS = {
    "Round": ("#10B981", "rgba(16,185,129,0.14)"),
    "Fraud": ("#E5A93C", "rgba(229,169,60,0.14)"),
    "Launch": ("#3B82F6", "rgba(59,130,246,0.14)"),
    "Escalation": ("#E05A5A", "rgba(224,90,90,0.14)"),
    "General": ("#939BAE", "rgba(147,155,174,0.14)"),
}


class _ScenarioRowWidget(QFrame):
    """Tactile scenario row with hover rail preview, press detent, star toggle, and active bar."""

    starToggled = Signal(int, bool)

    def __init__(
        self, scenario: Scenario, selected: bool, theme: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.scenario = scenario
        self._selected = selected
        self._theme = theme
        self._hovered = False
        self._pressed = False
        self.setObjectName("ScenarioRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        t = get_tokens(theme)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 8, 8)
        outer.setSpacing(6)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)

        self._title_lbl = QLabel(scenario.title)
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setMinimumWidth(0)
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.MinimumExpanding)
        text_col.addWidget(self._title_lbl, 1)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        cat_fg, cat_bg = _CATEGORY_COLORS.get(
            scenario.category, ("#939BAE", "rgba(147,155,174,0.14)")
        )
        cat_pill = QLabel(scenario.category)
        cat_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        cat_pill.setStyleSheet(
            f"background-color: {cat_bg}; color: {cat_fg}; border-radius: 4px; "
            "padding: 2px 6px; font-size: 10.5px; font-weight: 600;"
        )
        meta_row.addWidget(cat_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        code_lbl = QLabel(scenario.code)
        code_lbl.setProperty("mono", True)
        code_lbl.setMinimumWidth(0)
        code_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        code_lbl.setStyleSheet(f"color: {t['hint']}; font-size: 10.5px; background: transparent;")
        meta_row.addWidget(code_lbl, 1, Qt.AlignmentFlag.AlignVCenter)
        text_col.addLayout(meta_row)

        outer.addLayout(text_col, 1)

        star_btn = QPushButton()
        star_btn.setFixedSize(26, 26)
        star_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        star_btn.setToolTip("Unpin from Starred" if scenario.starred else "Pin to Starred")
        star_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 0; }}"
            f"QPushButton:hover {{ background-color: {t['control_hover']}; border-color: {t['border']}; }}"
            f"QPushButton:pressed {{ background-color: {t['control_pressed']}; padding-top: 1px; }}"
        )
        star_color = t["amber"] if scenario.starred else t["hint"]
        star_btn.setIcon(
            make_icon("star_filled" if scenario.starred else "star", star_color, 14)
        )
        star_btn.clicked.connect(self._on_star)
        outer.addWidget(star_btn, 0, Qt.AlignmentFlag.AlignTop)

        self._apply_row_style()

    def _apply_row_style(self) -> None:
        t = get_tokens(self._theme)
        if self._selected:
            bg = (
                t["accent_tint_pressed"]
                if self._pressed
                else (t["accent_tint_hover"] if self._hovered else t["accent_tint"])
            )
            left_border = f"3px solid {t['accent']}"
            title_weight = "600"
            title_color = t["ink"]
        elif self._pressed:
            bg = t["row_pressed"]
            left_border = f"2px solid {t['accent_border']}"
            title_weight = "500"
            title_color = t["ink"]
        elif self._hovered:
            bg = t["row_hover"]
            left_border = f"2px solid {t['border_strong']}"
            title_weight = "500"
            title_color = t["ink"]
        else:
            bg = "transparent"
            left_border = "2px solid transparent"
            title_weight = "500"
            title_color = t["ink"]

        self.setStyleSheet(
            f"QFrame#ScenarioRow {{ background-color: {bg}; border-left: {left_border}; "
            "border-radius: 5px; }"
        )
        self._title_lbl.setStyleSheet(
            f"font-size: 12.5px; font-weight: {title_weight}; "
            f"color: {title_color}; background: transparent;"
        )

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self._apply_row_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self._pressed = False
        self._apply_row_style()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._apply_row_style()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._pressed:
            self._pressed = False
            self._apply_row_style()
        super().mouseReleaseEvent(event)

    def preferred_height_for_width(self, row_width: int) -> int:
        """Compute exact item height so multi-line scenario titles never clip vertically."""
        text_w = max(110, row_width - 60)
        font = self._title_lbl.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.DemiBold)
        fm = QFontMetrics(font)
        rect = fm.boundingRect(0, 0, text_w, 1000, Qt.TextFlag.TextWordWrap, self.scenario.title)
        return max(66, rect.height() + 56)

    def _on_star(self) -> None:
        if self.scenario.id is not None:
            self.starToggled.emit(self.scenario.id, not self.scenario.starred)


class QuickCaseView(QWidget):
    """Primary workspace: Scenario Picker + Active Case Form + Excel/Teams 1-click actions."""

    caseSaved = Signal()
    toastRequested = Signal(str, str)

    def __init__(
        self, db: Database, settings: AppSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._theme = settings.theme
        self._scenarios: list[Scenario] = []
        self._selected_scenario: Scenario | None = None
        self._editing_case_id: int | None = None
        self._sheet_snapshot: SheetSnapshot | None = None
        self._active_category = "All"
        self._raw_issue_tpl = ""
        self._raw_reasoning_tpl = ""
        self._raw_conclusion_tpl = ""
        self._column_o_manual_override = False
        self._syncing_templates = False
        self._initialized = False
        self._is_dirty = False
        self._was_followup_visible = False
        self._last_ai_ticket_id = ""
        self._last_ai_case_date = ""
        self._ai_provider_override: AIProvider | None = None
        self._polish_worker: AIWorker | None = None
        self._pre_polish_conclusion: str | None = None
        self._polish_dot_phase = 0
        self._polish_dot_timer = QTimer(self)
        self._polish_dot_timer.setInterval(340)
        self._polish_dot_timer.timeout.connect(self._tick_polish_dots)

        self._build_ui()
        self.reload_data()
        self.reset_blank_case(select_first=True)
        self._initialized = True

    # ── UI Construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setChildrenCollapsible(False)
        self.splitter = splitter
        splitter.splitterMoved.connect(lambda *_: self._relayout_scenario_rows())
        root.addWidget(splitter)

        # ── Left Pane: Scenario Picker (~30%) ──
        left = QFrame()
        left.setObjectName("ScenarioPane")
        left.setMinimumWidth(205)
        left.setMaximumWidth(380)
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(10, 10, 10, 10)
        left_l.setSpacing(8)

        hdr = SplitFlowLayout(margin=0, h_spacing=6, v_spacing=5)
        sc_title = QLabel("Scenarios")
        sc_title.setProperty("role", "pageTitle")
        self.scenario_count_lbl = QLabel("0")
        self.scenario_count_lbl.setProperty("mono", True)
        self.scenario_count_lbl.setProperty("role", "hint")
        title_grp = make_inline_group(sc_title, self.scenario_count_lbl, spacing=5)
        hdr.addWidget(title_grp)

        self.blank_btn = QPushButton("+ Blank")
        self.blank_btn.setToolTip("Start a blank case")
        self.blank_btn.clicked.connect(self._on_blank_case_clicked)
        hdr.addWidget(self.blank_btn)
        left_l.addLayout(hdr)

        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(0)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setPlaceholderText("Search scenarios... (Ctrl+K)")
        self.search_input.textChanged.connect(self._render_scenario_list)
        self.search_input.returnPressed.connect(self._apply_top_filtered_scenario)
        search_row.addWidget(self.search_input, 1)
        left_l.addLayout(search_row)

        # Category filter chips (responsive FlowLayout — never clips chip text)
        cats_flow = FlowLayout(margin=0, h_spacing=4, v_spacing=4)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        cats = ["All", "Starred", "Round", "Launch", "Fraud", "Escalation", "General"]
        for cat in cats:
            btn = QPushButton(cat)
            btn.setCheckable(True)
            btn.setProperty("chip", True)
            if cat == "All":
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, c=cat: self._select_category(c))
            self._cat_group.addButton(btn)
            cats_flow.addWidget(btn)
        left_l.addLayout(cats_flow)

        self.scenario_list = QListWidget()
        self.scenario_list.setObjectName("ScenarioList")
        self.scenario_list.setSpacing(2)
        self.scenario_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.scenario_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scenario_list.itemClicked.connect(self._on_scenario_item_clicked)
        self.scenario_list.itemActivated.connect(self._on_scenario_item_clicked)
        left_l.addWidget(self.scenario_list, 1)

        splitter.addWidget(left)

        # ── Right Pane: Active Case Form + Sticky Footer (~68%) ──
        right = QWidget()
        right.setMinimumWidth(0)
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        right_l.setSpacing(0)

        # Scrollable workspace body (strictly conforms to viewport width, zero horizontal clipping)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(0)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setMinimumWidth(0)
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body_l = QVBoxLayout(body)
        body_l.setContentsMargins(14, 12, 14, 16)
        body_l.setSpacing(10)

        # 1. Top Case Header Bar (title left + actions right on wide screens, wraps cleanly when narrow)
        top_hdr = SplitFlowLayout(margin=0, h_spacing=10, v_spacing=6)
        self.active_title_lbl = QLabel("Quick Case")
        self.active_title_lbl.setProperty("role", "pageTitle")
        self.active_title_lbl.setWordWrap(True)
        self.active_title_lbl.setMinimumWidth(0)
        self.active_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top_hdr.addWidget(self.active_title_lbl)

        self.ai_autofill_btn = QPushButton("AI Auto-Fill")
        self.ai_autofill_btn.setProperty("chip", True)
        self.ai_autofill_btn.setToolTip(
            "Extract fields, scenario & draft from Teams text, analyst context, and/or screenshots (Ctrl+Shift+A)"
        )
        self.ai_autofill_btn.clicked.connect(self.open_ai_extract_dialog)

        # Live / Practice segmented toggle (kept together as one unit)
        self._type_group = QButtonGroup(self)
        self._type_group.setExclusive(True)
        self.btn_live = QPushButton("Live")
        self.btn_live.setCheckable(True)
        self.btn_live.setChecked(True)
        self.btn_live.setProperty("chip", True)
        self.btn_practice = QPushButton("Practice")
        self.btn_practice.setCheckable(True)
        self.btn_practice.setProperty("chip", True)
        self._type_group.addButton(self.btn_live)
        self._type_group.addButton(self.btn_practice)
        self.btn_live.clicked.connect(self._on_state_or_type_changed)
        self.btn_practice.clicked.connect(self._on_state_or_type_changed)
        type_seg = make_inline_group(self.btn_live, self.btn_practice, spacing=4)

        self.editing_badge_lbl = QLabel("")
        self.editing_badge_lbl.setProperty("mono", True)
        self.editing_badge_lbl.hide()

        self.case_status_pill = QLabel("Draft")
        self.case_status_pill.setProperty("mono", True)

        top_actions_grp = make_flow_group(
            self.ai_autofill_btn,
            type_seg,
            self.editing_badge_lbl,
            self.case_status_pill,
            h_spacing=6,
            v_spacing=5,
        )
        top_hdr.addWidget(top_actions_grp)
        body_l.addLayout(top_hdr)

        # Dates & Shift meta strip (dates left, Shift badge right)
        meta_split = SplitFlowLayout(margin=0, h_spacing=10, v_spacing=5)

        lbl_sd = QLabel("Shift Date:")
        lbl_sd.setProperty("role", "fieldLabel")
        self.shift_date_input = QLineEdit()
        self.shift_date_input.setProperty("mono", True)
        self.shift_date_input.setFixedWidth(98)
        self.shift_date_input.textChanged.connect(self._refresh_guardrails)
        sd_wrap = make_inline_group(lbl_sd, self.shift_date_input, spacing=5)

        lbl_cd = QLabel("Case Date:")
        lbl_cd.setProperty("role", "fieldLabel")
        self.case_date_input = QLineEdit()
        self.case_date_input.setProperty("mono", True)
        self.case_date_input.setFixedWidth(98)
        self.case_date_input.textChanged.connect(self._refresh_guardrails)
        cd_wrap = make_inline_group(lbl_cd, self.case_date_input, spacing=5)

        dates_grp = make_flow_group(sd_wrap, cd_wrap, h_spacing=10, v_spacing=5)

        lbl_sh = QLabel("Shift:")
        lbl_sh.setProperty("role", "fieldLabel")
        self.shift_badge_lbl = QLabel(self.settings.default_shift)
        self.shift_badge_lbl.setProperty("mono", True)
        self.shift_badge_lbl.setProperty("role", "hint")
        sh_wrap = make_inline_group(lbl_sh, self.shift_badge_lbl, spacing=5)

        meta_split.addWidget(dates_grp)
        meta_split.addWidget(sh_wrap)
        body_l.addLayout(meta_split)

        # 2. Inline Runbook Reminder Strip
        self.reminder_strip = QFrame()
        self.reminder_strip.setObjectName("ReminderStrip")
        rem_l = QHBoxLayout(self.reminder_strip)
        rem_l.setContentsMargins(10, 7, 10, 7)
        rem_l.setSpacing(8)
        self.reminder_icon = QLabel()
        self.reminder_icon.setFixedSize(16, 16)
        self.reminder_lbl = QLabel(
            "Runbook Reminder: Only share Operator Request, Operator Response, and Hand History. Never share Provider logs or Full Log."
        )
        self.reminder_lbl.setWordWrap(True)
        self.reminder_lbl.setStyleSheet("font-size: 12px; background: transparent;")
        rem_l.addWidget(self.reminder_icon, 0, Qt.AlignmentFlag.AlignTop)
        rem_l.addWidget(self.reminder_lbl, 1)
        body_l.addWidget(self.reminder_strip)

        # 3. Mandatory Fields Panel (Excel Columns A-P)
        self.mand_panel = QFrame()
        self.mand_panel.setProperty("panel", True)
        mand_l = QVBoxLayout(self.mand_panel)
        mand_l.setContentsMargins(12, 10, 12, 12)
        mand_l.setSpacing(8)

        mand_hdr = QHBoxLayout()
        ml = QLabel("MANDATORY FIELDS (EXCEL COLUMNS A-P)")
        ml.setProperty("role", "sectionLabel")
        mand_hdr.addWidget(ml)
        mand_hdr.addStretch()
        self.range_status_lbl = QLabel("A-P Ready")
        self.range_status_lbl.setProperty("mono", True)
        self.range_status_lbl.setStyleSheet("font-size: 11px; font-weight: 600; color: #10B981;")
        mand_hdr.addWidget(self.range_status_lbl)
        mand_l.addLayout(mand_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        # Row 1: Ticket ID | Operator / Customer | Case State
        grid.addWidget(self._field_label("TICKET ID"), 0, 0)
        grid.addWidget(self._field_label("OPERATOR / CUSTOMER"), 0, 1)
        grid.addWidget(self._field_label("CASE STATE"), 0, 2)

        self.ticket_id_input = QLineEdit()
        self.ticket_id_input.setClearButtonEnabled(True)
        self.ticket_id_input.setProperty("mono", True)
        self.ticket_id_input.setPlaceholderText("Teams - Nova Code / P-5391")
        t_comp = QCompleter(TICKET_PREFIXES, self)
        t_comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        t_comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.ticket_id_input.setCompleter(t_comp)
        self.ticket_id_input.textChanged.connect(self._on_case_edited)

        self.operator_combo = QComboBox()
        self.operator_combo.setEditable(True)
        self.operator_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.operator_combo.lineEdit().setPlaceholderText("Select or type operator...")
        self.operator_combo.currentTextChanged.connect(self._on_case_edited)

        self.case_state_combo = QComboBox()
        self.case_state_combo.addItems(CASE_STATES)
        self.case_state_combo.currentTextChanged.connect(self._on_state_or_type_changed)

        grid.addWidget(self.ticket_id_input, 1, 0)
        grid.addWidget(self.operator_combo, 1, 1)
        grid.addWidget(self.case_state_combo, 1, 2)

        # Row 2: Actions Taken | Escalated To | Recorded
        grid.addWidget(self._field_label("ACTIONS TAKEN"), 2, 0)
        grid.addWidget(self._field_label("ESCALATED TO"), 2, 1)
        grid.addWidget(self._field_label("RECORDED IN TICKET / HANDOVER"), 2, 2)

        self.actions_combo = QComboBox()
        self.actions_combo.addItems(ACTIONS_TAKEN_OPTIONS)
        self.actions_combo.currentTextChanged.connect(self._refresh_guardrails)

        self.escalated_combo = QComboBox()
        self.escalated_combo.setEditable(False)
        self.escalated_combo.addItems(ESCALATED_TO_OPTIONS)
        self.escalated_combo.setToolTip(
            "Excel Column M: leave blank, 'Provider', or 'Internal Team (Alex / Genimir / Pedro)'"
        )
        self.escalated_combo.currentTextChanged.connect(self._on_col_o_inputs_changed)
        self.escalated_combo.currentTextChanged.connect(self._refresh_guardrails)

        self.recorded_combo = QComboBox()
        self.recorded_combo.addItems(RECORDED_OPTIONS)

        grid.addWidget(self.actions_combo, 3, 0)
        grid.addWidget(self.escalated_combo, 3, 1)
        grid.addWidget(self.recorded_combo, 3, 2)

        mand_l.addLayout(grid)
        body_l.addWidget(self.mand_panel)

        # 4. Column O Dual-Timestamp Builder (Live cases only — hidden for Practice)
        self.col_o_panel = QFrame()
        self.col_o_panel.setProperty("panel", True)
        col_o_l = QVBoxLayout(self.col_o_panel)
        col_o_l.setContentsMargins(12, 10, 12, 12)
        col_o_l.setSpacing(8)

        col_o_hdr = QLabel("CURRENT TICKET SITUATION (COLUMN O — OPERATOR MSG & ACTION TIME)")
        col_o_hdr.setProperty("role", "sectionLabel")
        col_o_hdr.setWordWrap(True)
        col_o_l.addWidget(col_o_hdr)

        # Row 1: Operator Msg Time + Action Time (wraps cleanly on ultra-narrow screens)
        ts_flow = FlowLayout(margin=0, h_spacing=12, v_spacing=6)

        op_wrap = QWidget()
        op_wrap.setProperty("transparent", True)
        op_col = QVBoxLayout(op_wrap)
        op_col.setContentsMargins(0, 0, 0, 0)
        op_col.setSpacing(3)
        op_col.addWidget(self._field_label("OPERATOR MSG (BRT)"))
        op_h = QHBoxLayout()
        op_h.setSpacing(4)
        self.op_time_input = QLineEdit()
        self.op_time_input.setProperty("mono", True)
        self.op_time_input.setFixedWidth(68)
        self.op_time_input.setPlaceholderText("HH:MM")
        self.op_time_input.textChanged.connect(self._on_col_o_inputs_changed)
        self.op_now_btn = QPushButton("Now")
        self.op_now_btn.setMinimumWidth(52)
        self.op_now_btn.clicked.connect(self._set_op_time_now)
        op_h.addWidget(self.op_time_input)
        op_h.addWidget(self.op_now_btn)
        op_col.addLayout(op_h)
        ts_flow.addWidget(op_wrap)

        act_wrap = QWidget()
        act_wrap.setProperty("transparent", True)
        act_col = QVBoxLayout(act_wrap)
        act_col.setContentsMargins(0, 0, 0, 0)
        act_col.setSpacing(3)
        act_col.addWidget(self._field_label("ACTION TIME (BRT)"))
        act_h = QHBoxLayout()
        act_h.setSpacing(4)
        self.action_time_input = QLineEdit()
        self.action_time_input.setProperty("mono", True)
        self.action_time_input.setFixedWidth(68)
        self.action_time_input.setPlaceholderText("HH:MM")
        self.action_time_input.textChanged.connect(self._on_col_o_inputs_changed)
        self.act_now_btn = QPushButton("Now")
        self.act_now_btn.setMinimumWidth(52)
        self.act_now_btn.clicked.connect(self._set_action_time_now)
        act_h.addWidget(self.action_time_input)
        act_h.addWidget(self.act_now_btn)
        act_col.addLayout(act_h)
        ts_flow.addWidget(act_wrap)
        col_o_l.addLayout(ts_flow)

        # Row 2: Stage / Outcome pills in a wrapping FlowLayout
        col_o_l.addWidget(self._field_label("STAGE / OUTCOME"))
        stg_flow = FlowLayout(margin=0, h_spacing=5, v_spacing=5)
        self._stage_group = QButtonGroup(self)
        self._stage_group.setExclusive(True)
        self._stage_buttons: dict[str, QPushButton] = {}
        for label, value in SITUATION_STAGES:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("chip", True)
            if value == "Resolved":
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, v=value: self._on_stage_clicked(v))
            self._stage_group.addButton(btn)
            self._stage_buttons[value] = btn
            stg_flow.addWidget(btn)
        col_o_l.addLayout(stg_flow)

        col_o_l.addWidget(self._field_label("EDITABLE PREVIEW (PASTED INTO COLUMN O)"))
        self.current_situation_input = QLineEdit()
        self.current_situation_input.setMinimumWidth(0)
        self.current_situation_input.setProperty("mono", True)
        self.current_situation_input.setPlaceholderText("Operator (21:18) > Team > Resolved (21:24)")
        self.current_situation_input.textEdited.connect(self._on_col_o_manual_edit)
        self.current_situation_input.textChanged.connect(self._refresh_guardrails)
        col_o_l.addWidget(self.current_situation_input)
        body_l.addWidget(self.col_o_panel)

        # 5. Dynamic Template Variable Bar
        self.variable_bar = VariableBar()
        self.variable_bar.valuesChanged.connect(self._apply_template_variables)
        body_l.addWidget(self.variable_bar)

        # 6. Case Texts Panel (Issue Summary, Reasoning, Conclusion)
        self.text_panel = QFrame()
        self.text_panel.setProperty("panel", True)
        text_l = QVBoxLayout(self.text_panel)
        text_l.setContentsMargins(12, 10, 12, 12)
        text_l.setSpacing(6)

        text_l.addWidget(self._field_label("ISSUE SUMMARY (COLUMN I)"))
        self.issue_summary_input = QLineEdit()
        self.issue_summary_input.setPlaceholderText("Short summary of what the operator reported...")
        self.issue_summary_input.textChanged.connect(self._on_case_edited)
        text_l.addWidget(self.issue_summary_input)

        text_l.addWidget(self._field_label("REASONING (COLUMN K)"))
        self.reasoning_edit = QPlainTextEdit()
        self.reasoning_edit.setFixedHeight(64)
        self.reasoning_edit.setPlaceholderText("Technical justification of what you checked and concluded...")
        self.reasoning_edit.textChanged.connect(self._on_case_edited)
        text_l.addWidget(self.reasoning_edit)

        conc_hdr = QHBoxLayout()
        conc_hdr.setSpacing(6)
        conc_hdr.addWidget(self._field_label("CONCLUSION — REPLY FOR TEAMS & COLUMN L"))
        conc_hdr.addStretch()

        self.ai_undo_polish_btn = QPushButton("Undo")
        self.ai_undo_polish_btn.setProperty("chip", True)
        self.ai_undo_polish_btn.setToolTip("Revert the last AI Polish change")
        self.ai_undo_polish_btn.clicked.connect(self.undo_polish_reply)
        self.ai_undo_polish_btn.hide()
        conc_hdr.addWidget(self.ai_undo_polish_btn)

        self.ai_polish_btn = QPushButton("AI Polish")
        self.ai_polish_btn.setProperty("chip", True)
        self.ai_polish_btn.setToolTip(
            "Polish formal L1 English tone via AI CLI (guardrail-safe, preserves IDs & placeholders)"
        )
        self.ai_polish_btn.clicked.connect(self.polish_reply_with_ai)
        conc_hdr.addWidget(self.ai_polish_btn)

        self.inline_copy_reply_btn = QPushButton("Copy Text")
        self.inline_copy_reply_btn.setProperty("chip", True)
        self.inline_copy_reply_btn.clicked.connect(self.copy_reply_for_teams)
        conc_hdr.addWidget(self.inline_copy_reply_btn)
        text_l.addLayout(conc_hdr)

        self.conclusion_edit = QPlainTextEdit()
        self.conclusion_edit.setMinimumHeight(155)
        self.conclusion_edit.setPlaceholderText("Formal client reply (newlines preserved inside single Excel cell)...")
        self.conclusion_edit.textChanged.connect(self._on_case_edited)
        text_l.addWidget(self.conclusion_edit)
        body_l.addWidget(self.text_panel)

        # 7. Collapsible Optional Technical Details (Excel Columns Q-Z)
        self.opt_container = QFrame()
        self.opt_container.setProperty("panel", True)
        opt_outer = QVBoxLayout(self.opt_container)
        opt_outer.setContentsMargins(12, 8, 12, 8)
        opt_outer.setSpacing(8)

        opt_toggle_row = QHBoxLayout()
        self.opt_toggle_btn = QPushButton(
            "  Optional Technical Details (Excel Columns Q-Z) — Provider, UTC, Money / Amount"
        )
        self.opt_toggle_btn.setProperty("variant", "ghost")
        self.opt_toggle_btn.setStyleSheet("text-align: left; font-size: 12px; font-weight: 600;")
        self.opt_toggle_btn.setCheckable(True)
        self.opt_toggle_btn.clicked.connect(self._toggle_optional_panel)
        opt_toggle_row.addWidget(self.opt_toggle_btn, 1)

        self.include_opt_checkbox = QCheckBox("Include Q-Z in Excel Copy")
        self.include_opt_checkbox.setChecked(self.settings.include_optional_on_copy)
        self.include_opt_checkbox.toggled.connect(self._update_copy_button_label)
        opt_toggle_row.addWidget(self.include_opt_checkbox)
        opt_outer.addLayout(opt_toggle_row)

        self.opt_fields_widget = QWidget()
        self.opt_fields_widget.setProperty("transparent", True)
        opt_grid = QGridLayout(self.opt_fields_widget)
        opt_grid.setContentsMargins(0, 4, 0, 4)
        opt_grid.setHorizontalSpacing(10)
        opt_grid.setVerticalSpacing(6)

        opt_grid.addWidget(self._field_label("PROVIDER (Q)"), 0, 0)
        opt_grid.addWidget(self._field_label("WHERE ISSUE SITS (W)"), 0, 1)
        opt_grid.addWidget(self._field_label("OPERATORS AFFECTED (U)"), 0, 2)

        self.provider_combo = QComboBox()
        self.provider_combo.setEditable(True)
        self.provider_combo.currentTextChanged.connect(self._refresh_guardrails)

        self.where_sits_combo = QComboBox()
        self.where_sits_combo.addItems(WHERE_ISSUE_SITS_OPTIONS)

        self.ops_affected_input = QLineEdit()
        self.ops_affected_input.setProperty("mono", True)
        self.ops_affected_input.setPlaceholderText("1")
        self.ops_affected_input.textChanged.connect(self._refresh_guardrails)

        opt_grid.addWidget(self.provider_combo, 1, 0)
        opt_grid.addWidget(self.where_sits_combo, 1, 1)
        opt_grid.addWidget(self.ops_affected_input, 1, 2)

        opt_grid.addWidget(self._field_label("MONEY / BALANCE? (X)"), 2, 0)
        opt_grid.addWidget(self._field_label("AMOUNT IN EUR (Y)"), 2, 1)
        opt_grid.addWidget(self._field_label("SCOPE CHECKED? (V)"), 2, 2)

        self.money_combo = QComboBox()
        self.money_combo.addItems(YES_NO_OPTIONS)
        self.money_combo.currentTextChanged.connect(self._refresh_guardrails)

        self.amount_eur_input = QLineEdit()
        self.amount_eur_input.setProperty("mono", True)
        self.amount_eur_input.setPlaceholderText("e.g. 5400.00")
        self.amount_eur_input.textChanged.connect(self._refresh_guardrails)

        self.scope_checked_combo = QComboBox()
        self.scope_checked_combo.addItems(YES_NO_OPTIONS)

        opt_grid.addWidget(self.money_combo, 3, 0)
        opt_grid.addWidget(self.amount_eur_input, 3, 1)
        opt_grid.addWidget(self.scope_checked_combo, 3, 2)

        opt_grid.addWidget(self._field_label("SESSION/ROUND ID INC.? (R)"), 4, 0)
        opt_grid.addWidget(self._field_label("TIME IN UTC INC.? (S)"), 4, 1)
        opt_grid.addWidget(self._field_label("ERROR TEXT INC.? (T)"), 4, 2)

        self.id_inc_combo = QComboBox()
        self.id_inc_combo.addItems(YES_NO_NA_OPTIONS)
        self.utc_inc_combo = QComboBox()
        self.utc_inc_combo.addItems(YES_NO_NA_OPTIONS)
        self.err_inc_combo = QComboBox()
        self.err_inc_combo.addItems(YES_NO_NA_OPTIONS)

        opt_grid.addWidget(self.id_inc_combo, 5, 0)
        opt_grid.addWidget(self.utc_inc_combo, 5, 1)
        opt_grid.addWidget(self.err_inc_combo, 5, 2)

        opt_grid.addWidget(self._field_label("KNOWN OUTCOME (Z)"), 6, 0, 1, 3)
        self.known_outcome_input = QLineEdit()
        self.known_outcome_input.setPlaceholderText("Optional summary for solved cases...")
        opt_grid.addWidget(self.known_outcome_input, 7, 0, 1, 3)

        self.opt_fields_widget.hide()
        opt_outer.addWidget(self.opt_fields_widget)
        body_l.addWidget(self.opt_container)

        # 8. Conditional Open-Case Follow-up Panel (Excel Columns AS-AZ)
        self.followup_panel = QFrame()
        self.followup_panel.setObjectName("FollowUpPanel")
        fu_l = QVBoxLayout(self.followup_panel)
        fu_l.setContentsMargins(12, 10, 12, 12)
        fu_l.setSpacing(8)

        fu_hdr = QHBoxLayout()
        fu_title = QLabel("OPEN-CASE FOLLOW-UP (EXCEL COLUMNS AS-AZ)")
        fu_title.setProperty("role", "sectionLabel")
        fu_hdr.addWidget(fu_title)
        fu_hdr.addStretch()
        fu_hint = QLabel("Paste directly into Column AS (protects AA-AR formulas)")
        fu_hint.setProperty("mono", True)
        fu_hint.setProperty("role", "hint")
        fu_hdr.addWidget(fu_hint)
        fu_l.addLayout(fu_hdr)

        fu_grid = QGridLayout()
        fu_grid.setHorizontalSpacing(10)
        fu_grid.setVerticalSpacing(6)

        fu_grid.addWidget(self._field_label("PRIORITY (AS)"), 0, 0)
        fu_grid.addWidget(self._field_label("ESCALATE NOW? (AT)"), 0, 1)
        fu_grid.addWidget(self._field_label("WHY UNRESOLVED (AU)"), 0, 2)

        self.priority_combo = QComboBox()
        self.priority_combo.addItems(PRIORITIES)
        self.escalate_now_combo = QComboBox()
        self.escalate_now_combo.addItems(["No", "Yes"])
        self.why_unresolved_combo = QComboBox()
        self.why_unresolved_combo.setEditable(True)
        self.why_unresolved_combo.addItems([""] + WHY_UNRESOLVED_OPTIONS)
        self.why_unresolved_combo.currentTextChanged.connect(self._refresh_guardrails)

        fu_grid.addWidget(self.priority_combo, 1, 0)
        fu_grid.addWidget(self.escalate_now_combo, 1, 1)
        fu_grid.addWidget(self.why_unresolved_combo, 1, 2)

        fu_grid.addWidget(self._field_label("FOLLOW UP CUSTOMER? (AW)"), 2, 0)
        fu_grid.addWidget(self._field_label("OWNER OF NEXT STEP (AY)"), 2, 1)
        fu_grid.addWidget(self._field_label("LAST UPDATED (AZ)"), 2, 2)

        self.fu_customer_combo = QComboBox()
        self.fu_customer_combo.addItems(["No", "Yes"])
        self.owner_combo = QComboBox()
        self.owner_combo.setEditable(True)
        self.owner_combo.addItems(OWNER_OPTIONS)
        self.owner_combo.currentTextChanged.connect(self._refresh_guardrails)

        lu_row = QHBoxLayout()
        lu_row.setSpacing(4)
        self.last_updated_input = QLineEdit()
        self.last_updated_input.setProperty("mono", True)
        self.lu_now_btn = QPushButton("Now")
        self.lu_now_btn.setMinimumWidth(56)
        self.lu_now_btn.clicked.connect(self._set_last_updated_now)
        lu_row.addWidget(self.last_updated_input, 1)
        lu_row.addWidget(self.lu_now_btn)
        lu_wrap = QWidget()
        lu_wrap.setProperty("transparent", True)
        lu_wrap.setLayout(lu_row)
        lu_row.setContentsMargins(0, 0, 0, 0)

        fu_grid.addWidget(self.fu_customer_combo, 3, 0)
        fu_grid.addWidget(self.owner_combo, 3, 1)
        fu_grid.addWidget(lu_wrap, 3, 2)

        fu_grid.addWidget(self._field_label("NEXT ACTION (AV)"), 4, 0, 1, 2)
        fu_grid.addWidget(self._field_label("NEXT UPDATE DUE (AX)"), 4, 2)

        self.next_action_input = QLineEdit()
        self.next_action_input.setPlaceholderText("Next action for this shift or next shift...")
        self.next_action_input.textChanged.connect(self._refresh_guardrails)
        self.next_due_input = QLineEdit()
        self.next_due_input.setProperty("mono", True)
        self.next_due_input.setPlaceholderText("Optional")

        fu_grid.addWidget(self.next_action_input, 5, 0, 1, 2)
        fu_grid.addWidget(self.next_due_input, 5, 2)
        fu_l.addLayout(fu_grid)

        # Quick Next-Action preset chips
        presets_row = QHBoxLayout()
        presets_row.setSpacing(4)
        for label, preset in [
            ("Provider 24h", NEXT_ACTION_PRESETS[0]),
            ("Internal 24h", NEXT_ACTION_PRESETS[1]),
            ("Wait Operator", NEXT_ACTION_PRESETS[2]),
        ]:
            pbtn = QPushButton(f"+ {label}")
            pbtn.setProperty("chip", True)
            pbtn.clicked.connect(
                lambda checked, txt=preset, b=pbtn: self._apply_next_action_preset(txt, b)
            )
            presets_row.addWidget(pbtn)
        presets_row.addStretch()
        fu_l.addLayout(presets_row)

        body_l.addWidget(self.followup_panel)
        body_l.addStretch()

        scroll.setWidget(body)
        right_l.addWidget(scroll, 1)

        # ── Pinned Bottom QA Banner + Sticky Action Footer ──
        self.sticky_footer = QFrame()
        self.sticky_footer.setObjectName("StickyFooter")
        footer_l = QVBoxLayout(self.sticky_footer)
        footer_l.setContentsMargins(14, 8, 14, 10)
        footer_l.setSpacing(8)

        self.guardrail_banner = GuardrailBanner()
        footer_l.addWidget(self.guardrail_banner)

        btn_row = FlowLayout(margin=0, h_spacing=6, v_spacing=6, push_last_right=True)

        self.copy_reply_btn = QPushButton("Copy Reply")
        self.copy_reply_btn.setToolTip("Copy formal Conclusion text for Microsoft Teams")
        self.copy_reply_btn.clicked.connect(self.copy_reply_for_teams)

        self.copy_excel_btn = QPushButton("Copy Excel A-P  [Ctrl+Enter]")
        self.copy_excel_btn.setProperty("variant", "primary")
        self.copy_excel_btn.setToolTip("Copy formatted row (HTML + TSV) to paste into Excel Column A")
        self.copy_excel_btn.clicked.connect(self.copy_excel_main)

        self.copy_followup_btn = QPushButton("Copy Follow-up AS-AZ")
        self.copy_followup_btn.setProperty("variant", "amber")
        self.copy_followup_btn.setToolTip("Copy Open-Case Follow-up (AS-AZ) to paste into Column AS")
        self.copy_followup_btn.clicked.connect(self.copy_excel_followup)

        self.save_case_btn = QPushButton("Save Shift")
        self.save_case_btn.setToolTip("Save / update case in local Shift Queue (Ctrl+S)")
        self.save_case_btn.clicked.connect(self.save_current_case)

        self.esc_tpl_btn = QPushButton("Escalation")
        self.esc_tpl_btn.setProperty("variant", "ghost")
        self.esc_tpl_btn.setToolTip("Generate Onboarding Guide Template 3 (Escalation)")
        self.esc_tpl_btn.clicked.connect(self.open_escalation_dialog)

        for b in (
            self.copy_reply_btn,
            self.copy_excel_btn,
            self.copy_followup_btn,
            self.save_case_btn,
            self.esc_tpl_btn,
        ):
            b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            b.setMinimumHeight(32)
            btn_row.addWidget(b)
        footer_l.addLayout(btn_row)

        # Ensure every QComboBox / QLineEdit in the form can shrink smoothly without forcing horizontal overflow
        for cb in right.findChildren(QComboBox):
            cb.setMinimumWidth(0)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(5)
        for le in right.findChildren(QLineEdit):
            if le not in (self.shift_date_input, self.case_date_input, self.op_time_input, self.action_time_input):
                le.setMinimumWidth(0)

        right_l.addWidget(self.sticky_footer)
        splitter.addWidget(right)
        splitter.setSizes([275, 760])

        self._refresh_icons()

    @staticmethod
    def _field_label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("role", "fieldLabel")
        lbl.setWordWrap(True)
        lbl.setMinimumWidth(0)
        return lbl

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._relayout_scenario_rows()

    def _relayout_scenario_rows(self) -> None:
        if not hasattr(self, "scenario_list") or self.scenario_list.count() == 0:
            return
        avail_w = max(180, self.scenario_list.viewport().width() - 4)
        for i in range(self.scenario_list.count()):
            it = self.scenario_list.item(i)
            w = self.scenario_list.itemWidget(it)
            if it is not None and isinstance(w, _ScenarioRowWidget):
                it.setSizeHint(QSize(0, w.preferred_height_for_width(avail_w)))

    # ── Theme & Icons ──────────────────────────────────────────────────────

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self.guardrail_banner.set_theme(mode)
        self.variable_bar.set_theme(mode)
        self._refresh_icons()
        self._update_case_status_pill()
        self._render_scenario_list()

    def _refresh_icons(self) -> None:
        t = get_tokens(self._theme)
        self.reminder_icon.setPixmap(make_icon("info", t["sky"], 15).pixmap(15, 15))
        set_button_base_icon(self.copy_reply_btn, make_icon("copy", t["ink"], 14))
        set_button_base_icon(self.copy_excel_btn, make_icon("copy", t["accent_ink"], 14))
        set_button_base_icon(self.copy_followup_btn, make_icon("copy", t["amber"], 14))
        set_button_base_icon(self.save_case_btn, make_icon("save", t["ink"], 14))
        set_button_base_icon(self.ai_autofill_btn, make_icon("spark", t["accent"], 13))
        set_button_base_icon(self.ai_polish_btn, make_icon("spark", t["accent"], 13))
        set_button_base_icon(self.ai_undo_polish_btn, make_icon("undo", t["muted"], 12))
        chevron = "chevron_down" if self.opt_toggle_btn.isChecked() else "chevron_right"
        self.opt_toggle_btn.setIcon(make_icon(chevron, t["muted"], 14))

    def _update_case_status_pill(self, custom_text: str | None = None, kind: str = "") -> None:
        t = get_tokens(self._theme)
        if custom_text is not None:
            text = custom_text
            state_kind = kind or "ok"
        elif self._is_dirty:
            text = f"Modified #{self._editing_case_id}" if self._editing_case_id else "Unsaved draft"
            state_kind = "warn"
        elif self._editing_case_id:
            text = f"Saved #{self._editing_case_id}"
            state_kind = "ok"
        else:
            text = "Draft ready"
            state_kind = "neutral"

        self.case_status_pill.setText(text)
        if state_kind == "ok":
            self.case_status_pill.setStyleSheet(
                f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                f"border: 1px solid {t['accent_border']}; border-radius: 4px; "
                "padding: 2px 7px; font-size: 10.5px; font-weight: 600;"
            )
        elif state_kind == "warn":
            self.case_status_pill.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 4px; "
                "padding: 2px 7px; font-size: 10.5px; font-weight: 600;"
            )
        else:
            self.case_status_pill.setStyleSheet(
                f"background-color: {t['control']}; color: {t['muted']}; "
                f"border: 1px solid {t['border']}; border-radius: 4px; "
                "padding: 2px 7px; font-size: 10.5px;"
            )

    def _on_case_edited(self) -> None:
        if self._initialized and not self._syncing_templates:
            if not self._is_dirty:
                self._is_dirty = True
                self._update_case_status_pill()
        self._refresh_guardrails()

    def set_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.shift_badge_lbl.setText(settings.default_shift)
        self.include_opt_checkbox.setChecked(settings.include_optional_on_copy)
        self._update_copy_button_label()

    def set_active_shift(self, shift: str) -> None:
        self.settings.default_shift = shift
        self.shift_badge_lbl.setText(shift)
        pulse_widget(self.shift_badge_lbl, "info", self._theme, duration_ms=360, radius=4.0)

    def set_sheet_snapshot(self, snapshot: SheetSnapshot) -> None:
        self._sheet_snapshot = snapshot
        self._refresh_guardrails()

    def load_sheet_row(self, sheet_row: SheetCaseRow) -> None:
        """Load a read-only case from the synced spreadsheet into Quick Case for follow-up/closing."""
        self.load_case_for_edit(sheet_row.case)
        self._editing_case_id = None
        self._is_dirty = False
        self.active_title_lbl.setText(
            f"From Sheet Row #{sheet_row.excel_row_number} — {sheet_row.case.ticket_id or sheet_row.case.operator_name}"
        )
        self.editing_badge_lbl.setText(f"[Sheet Row #{sheet_row.excel_row_number}]")
        self.editing_badge_lbl.setStyleSheet("color: #3B82F6; font-weight: 600;")
        self.editing_badge_lbl.show()
        self._update_case_status_pill(f"Sheet Row #{sheet_row.excel_row_number}", "ok")
        self._refresh_guardrails()
        pulse_widget(self.mand_panel, "info", self._theme, duration_ms=460, radius=8.0)

    # ── Data Loading & Scenario List ───────────────────────────────────────

    def reload_data(self) -> None:
        self._scenarios = self.db.list_scenarios()
        self._reload_lookups()
        self._render_scenario_list()

    def _reload_lookups(self) -> None:
        cur_op = self.operator_combo.currentText()
        ops = self.db.list_lookup_items("operator")
        self.operator_combo.blockSignals(True)
        self.operator_combo.clear()
        self.operator_combo.addItem("")
        self.operator_combo.addItems(ops)
        comp = QCompleter(ops, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.operator_combo.setCompleter(comp)
        self.operator_combo.setCurrentText(cur_op)
        self.operator_combo.blockSignals(False)

        cur_prov = self.provider_combo.currentText()
        provs = self.db.list_lookup_items("provider")
        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        self.provider_combo.addItem("")
        self.provider_combo.addItems(provs)
        pcomp = QCompleter(provs, self)
        pcomp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        pcomp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.provider_combo.setCompleter(pcomp)
        self.provider_combo.setCurrentText(cur_prov)
        self.provider_combo.blockSignals(False)

    def _select_category(self, category: str) -> None:
        self._active_category = category
        self._render_scenario_list()

    def _render_scenario_list(self) -> None:
        query = self.search_input.text().strip().lower()
        selected_code = self._selected_scenario.code if self._selected_scenario else ""
        self.scenario_list.clear()

        avail_w = max(195, self.scenario_list.viewport().width() - 6)
        shown = 0
        for sc in self._scenarios:
            if self._active_category == "Starred" and not sc.starred:
                continue
            if self._active_category not in ("All", "Starred") and sc.category != self._active_category:
                continue
            if query:
                hay = f"{sc.title} {sc.code} {sc.category} {sc.default_issue_summary} {sc.response_template}".lower()
                if query not in hay:
                    continue

            shown += 1
            item = QListWidgetItem(self.scenario_list)
            item.setData(Qt.ItemDataRole.UserRole, sc.code)
            row_w = _ScenarioRowWidget(sc, sc.code == selected_code, self._theme)
            row_w.starToggled.connect(self._on_star_toggled)
            item.setSizeHint(QSize(0, row_w.preferred_height_for_width(avail_w)))
            self.scenario_list.addItem(item)
            self.scenario_list.setItemWidget(item, row_w)

        total = len(self._scenarios)
        if shown == total:
            self.scenario_count_lbl.setText(f"({total})")
        else:
            self.scenario_count_lbl.setText(f"({shown}/{total})")

    def _apply_top_filtered_scenario(self) -> None:
        if self.scenario_list.count() == 0:
            shake_widget(self.search_input, amplitude=4.0, duration_ms=220)
            self.toastRequested.emit("No scenario matches your filter.", "warn")
            return
        first = self.scenario_list.item(0)
        if first is not None:
            self._on_scenario_item_clicked(first)

    def _on_star_toggled(self, scenario_id: int, starred: bool) -> None:
        target = next((s for s in self._scenarios if s.id == scenario_id), None)
        self.db.toggle_scenario_star(scenario_id, starred)
        self._scenarios = self.db.list_scenarios()
        self._render_scenario_list()
        if target is not None:
            action = "Pinned to Starred" if starred else "Removed from Starred"
            self.toastRequested.emit(f"{action}: {target.title}", "ok")

    def _on_scenario_item_clicked(self, item: QListWidgetItem) -> None:
        code = item.data(Qt.ItemDataRole.UserRole)
        sc = next((s for s in self._scenarios if s.code == code), None)
        if sc:
            self.apply_scenario(sc)

    def _on_blank_case_clicked(self) -> None:
        self.reset_blank_case(select_first=False)
        flash_button_confirm(self.blank_btn, "Cleared", kind="ok", duration_ms=950, theme=self._theme)
        pulse_widget(self.mand_panel, "info", self._theme, duration_ms=380, radius=8.0)
        self.ticket_id_input.setFocus()

    def apply_scenario_by_code(self, code: str) -> bool:
        sc = next((s for s in self._scenarios if s.code == code), None)
        if sc is None:
            sc = self.db.get_scenario_by_code(code)
        if sc:
            self.apply_scenario(sc)
            return True
        return False

    def apply_scenario(self, sc: Scenario) -> None:
        """Pre-populate case fields, placeholders, Column O stage, and Follow-up defaults from a scenario."""
        self._selected_scenario = sc
        self._editing_case_id = None
        self._is_dirty = False
        self._last_ai_ticket_id = ""
        self._last_ai_case_date = ""
        self.editing_badge_lbl.hide()
        self.active_title_lbl.setText(sc.title)
        self._column_o_manual_override = False

        today = current_shift_date_str()
        now_t = current_hhmm_brt()
        if not self.shift_date_input.text().strip():
            self.shift_date_input.setText(today)
        if not self.case_date_input.text().strip():
            self.case_date_input.setText(today)
        if not self.op_time_input.text().strip():
            self.op_time_input.setText(now_t)
        self.action_time_input.setText(now_t)

        # Reminder strip
        if sc.runbook_tip.strip():
            self.reminder_lbl.setText(f"Runbook Reminder: {sc.runbook_tip}")
            self.reminder_strip.show()
        else:
            self.reminder_strip.hide()

        self._syncing_templates = True
        try:
            self.case_state_combo.setCurrentText(sc.default_case_state)
            self.actions_combo.setCurrentText(sc.default_actions_taken)
            self.escalated_combo.setCurrentText(normalize_escalated_to(sc.default_escalated_to))
            self.recorded_combo.setCurrentText("Yes")

            # Set Stage pill
            stage = sc.default_stage or ("Resolved" if sc.default_case_state == "Closed" else "Pending")
            if stage in self._stage_buttons:
                self._stage_buttons[stage].setChecked(True)
            self._rebuild_column_o()

            # Templates & placeholders — always start clean when switching scenarios (no stale values carried over)
            self._pre_polish_conclusion = None
            self.ai_undo_polish_btn.hide()
            self._raw_issue_tpl = sc.default_issue_summary
            self._raw_reasoning_tpl = sc.default_reasoning
            self._raw_conclusion_tpl = sc.response_template
            placeholders = extract_placeholders(
                self._raw_issue_tpl, self._raw_reasoning_tpl, self._raw_conclusion_tpl
            )
            self.variable_bar.clear_values()
            self.variable_bar.set_placeholders(placeholders, preserve_values=False)
        finally:
            self._syncing_templates = False

        self._apply_template_variables(self.variable_bar.get_values())

        # Optional technical defaults — reset cleanly to the newly selected scenario's defaults
        self.provider_combo.setCurrentText(sc.default_provider)
        self.where_sits_combo.setCurrentText(sc.default_where_sits)
        self.money_combo.setCurrentText("Yes" if sc.is_money_related else "No")
        self.amount_eur_input.clear()
        self.ops_affected_input.clear()
        self.known_outcome_input.clear()

        # Follow-up defaults
        self.priority_combo.setCurrentText(sc.default_priority or "Normal")
        self.escalate_now_combo.setCurrentText("No")
        self.why_unresolved_combo.setCurrentText(sc.default_why_unresolved)
        self.next_action_input.setText(sc.default_next_action)
        self.fu_customer_combo.setCurrentText("No")
        self.next_due_input.clear()
        self.last_updated_input.setText(current_last_updated_brt())

        self._is_dirty = False
        self._update_case_status_pill()
        self._on_state_or_type_changed()
        self._render_scenario_list()
        self._refresh_guardrails()

        if self._initialized:
            pulse_widget(self.variable_bar, "ok", self._theme, duration_ms=420, radius=8.0)
            pulse_widget(self.text_panel, "ok", self._theme, duration_ms=420, radius=8.0)

    def reset_blank_case(self, select_first: bool = False) -> None:
        self._editing_case_id = None
        self._is_dirty = False
        self._last_ai_ticket_id = ""
        self._last_ai_case_date = ""
        self.editing_badge_lbl.hide()
        self._column_o_manual_override = False

        today = current_shift_date_str()
        now_t = current_hhmm_brt()
        self._syncing_templates = True
        try:
            self.shift_date_input.setText(today)
            self.case_date_input.setText(today)
            self.btn_live.setChecked(True)
            self.ticket_id_input.clear()
            self.operator_combo.setCurrentText("")
            self.op_time_input.setText(now_t)
            self.action_time_input.setText(now_t)
            self.variable_bar.clear_values()
        finally:
            self._syncing_templates = False

        if select_first and self._scenarios:
            self.apply_scenario(self._scenarios[0])
            return

        self._selected_scenario = None
        self.active_title_lbl.setText("Blank / Custom Case")
        self.reminder_lbl.setText(
            "Runbook Reminder: Only share Operator Request, Operator Response, and Hand History. Never share Provider logs or Full Log."
        )
        self.reminder_strip.show()

        self._syncing_templates = True
        try:
            self.case_state_combo.setCurrentText("Closed")
            self.actions_combo.setCurrentText("Solved by me")
            self.escalated_combo.setCurrentText("")
            self.recorded_combo.setCurrentText("Yes")
            self._stage_buttons["Resolved"].setChecked(True)
            self._rebuild_column_o()

            self._raw_issue_tpl = ""
            self._raw_reasoning_tpl = ""
            self._raw_conclusion_tpl = ""
            self.variable_bar.set_placeholders([], preserve_values=False)
            self.issue_summary_input.clear()
            self.reasoning_edit.clear()
            self.conclusion_edit.clear()

            self.provider_combo.setCurrentText("")
            self.where_sits_combo.setCurrentText("")
            self.ops_affected_input.clear()
            self.money_combo.setCurrentText("")
            self.amount_eur_input.clear()
            self.scope_checked_combo.setCurrentText("")
            self.id_inc_combo.setCurrentText("")
            self.utc_inc_combo.setCurrentText("")
            self.err_inc_combo.setCurrentText("")
            self.known_outcome_input.clear()

            self.priority_combo.setCurrentText("Low")
            self.escalate_now_combo.setCurrentText("No")
            self.why_unresolved_combo.setCurrentText("")
            self.next_action_input.clear()
            self.fu_customer_combo.setCurrentText("No")
            self.next_due_input.clear()
            self.owner_combo.setCurrentText("Next shift")
            self.last_updated_input.setText(current_last_updated_brt())
        finally:
            self._syncing_templates = False

        self._is_dirty = False
        self._update_case_status_pill()
        self._on_state_or_type_changed()
        self._render_scenario_list()
        self._refresh_guardrails()

    def load_case_for_edit(self, case: CaseRecord) -> None:
        """Load an existing Shift Queue case back into Quick Case for updating/closing."""
        self._editing_case_id = case.id
        self._selected_scenario = (
            self.db.get_scenario_by_code(case.scenario_code) if case.scenario_code else None
        )
        self.active_title_lbl.setText(f"Editing Case — {case.ticket_id or f'#{case.id}'}")
        self.editing_badge_lbl.setText(f"[Editing #{case.id}]")
        self.editing_badge_lbl.setStyleSheet("color: #E5A93C; font-weight: 600;")
        self.editing_badge_lbl.show()

        self._syncing_templates = True
        try:
            self.shift_date_input.setText(case.shift_date)
            self.case_date_input.setText(case.case_date)
            self.shift_badge_lbl.setText(case.shift)
            if case.case_type == "Practice":
                self.btn_practice.setChecked(True)
            else:
                self.btn_live.setChecked(True)

            self.ticket_id_input.setText(case.ticket_id)
            self.operator_combo.setCurrentText(case.operator_name)
            self.case_state_combo.setCurrentText(case.case_state)
            self.actions_combo.setCurrentText(case.actions_taken)
            self.escalated_combo.setCurrentText(normalize_escalated_to(case.escalated_to))
            self.recorded_combo.setCurrentText(case.recorded or "Yes")

            self._column_o_manual_override = True
            self.op_time_input.setText(case.operator_msg_time)
            self.action_time_input.setText(case.action_time)
            if case.situation_stage in self._stage_buttons:
                self._stage_buttons[case.situation_stage].setChecked(True)
            self.current_situation_input.setText(case.current_situation)

            self._raw_issue_tpl = case.issue_summary
            self._raw_reasoning_tpl = case.reasoning
            self._raw_conclusion_tpl = case.conclusion
            self.variable_bar.set_placeholders([], preserve_values=False)
            self.variable_bar.set_value("Player ID", case.player_id, emit=False)
            self.variable_bar.set_value("Round ID", case.round_id, emit=False)
            self.variable_bar.set_value("Game", case.game_name, emit=False)

            self.issue_summary_input.setText(case.issue_summary)
            self.reasoning_edit.setPlainText(case.reasoning)
            self.conclusion_edit.setPlainText(case.conclusion)

            self.provider_combo.setCurrentText(case.provider)
            self.id_inc_combo.setCurrentText(case.session_or_round_id_included)
            self.utc_inc_combo.setCurrentText(case.time_in_utc_included)
            self.err_inc_combo.setCurrentText(case.error_text_included)
            self.ops_affected_input.setText(case.operators_affected)
            self.scope_checked_combo.setCurrentText(case.scope_checked)
            self.where_sits_combo.setCurrentText(case.where_issue_sits)
            self.money_combo.setCurrentText(case.money_involved)
            self.amount_eur_input.setText(case.amount_eur)
            self.known_outcome_input.setText(case.known_outcome)

            self.priority_combo.setCurrentText(case.priority or "Low")
            self.escalate_now_combo.setCurrentText(case.escalate_now or "No")
            self.why_unresolved_combo.setCurrentText(case.why_unresolved)
            self.next_action_input.setText(case.next_action)
            self.fu_customer_combo.setCurrentText(case.follow_up_customer or "No")
            self.next_due_input.setText(case.next_update_due)
            self.owner_combo.setCurrentText(case.owner_next_step or "Next shift")
            self.last_updated_input.setText(case.last_updated or current_last_updated_brt())
        finally:
            self._syncing_templates = False

        self._is_dirty = False
        self._update_case_status_pill()
        self._on_state_or_type_changed()
        self._render_scenario_list()
        self._refresh_guardrails()
        if self._initialized:
            pulse_widget(self.mand_panel, "warn", self._theme, duration_ms=420, radius=8.0)

    # ── Reactive Helpers ───────────────────────────────────────────────────

    def _current_stage(self) -> str:
        for val, btn in self._stage_buttons.items():
            if btn.isChecked():
                return val
        return "Resolved"

    def _set_op_time_now(self) -> None:
        self._column_o_manual_override = False
        self.op_time_input.setText(current_hhmm_brt())
        self._rebuild_column_o()
        flash_button_confirm(self.op_now_btn, "Set", kind="ok", duration_ms=900, theme=self._theme)
        pulse_widget(self.op_time_input, "ok", self._theme, duration_ms=360, radius=6.0)
        pulse_widget(self.current_situation_input, "ok", self._theme, duration_ms=420, radius=6.0)

    def _set_action_time_now(self) -> None:
        self._column_o_manual_override = False
        self.action_time_input.setText(current_hhmm_brt())
        self._rebuild_column_o()
        flash_button_confirm(self.act_now_btn, "Set", kind="ok", duration_ms=900, theme=self._theme)
        pulse_widget(self.action_time_input, "ok", self._theme, duration_ms=360, radius=6.0)
        pulse_widget(self.current_situation_input, "ok", self._theme, duration_ms=420, radius=6.0)

    def _set_last_updated_now(self) -> None:
        self.last_updated_input.setText(current_last_updated_brt())
        flash_button_confirm(self.lu_now_btn, "Set", kind="ok", duration_ms=900, theme=self._theme)
        pulse_widget(self.last_updated_input, "ok", self._theme, duration_ms=380, radius=6.0)

    def _apply_next_action_preset(self, preset: str, btn: QPushButton) -> None:
        self.next_action_input.setText(preset)
        flash_button_confirm(btn, "Applied", kind="ok", duration_ms=950, theme=self._theme)
        pulse_widget(self.next_action_input, "ok", self._theme, duration_ms=400, radius=6.0)

    def _on_stage_clicked(self, stage: str) -> None:
        self._column_o_manual_override = False
        if not self.action_time_input.text().strip():
            self.action_time_input.setText(current_hhmm_brt())
        self._rebuild_column_o()
        pulse_widget(self.current_situation_input, "ok", self._theme, duration_ms=380, radius=6.0)
        # Gently align Follow-up Why Unresolved if open
        aligned = False
        if stage == "Provider" and not self.why_unresolved_combo.currentText():
            self.why_unresolved_combo.setCurrentText("Waiting on provider")
            aligned = True
        elif stage == "Internal" and not self.why_unresolved_combo.currentText():
            self.why_unresolved_combo.setCurrentText("Waiting on internal team")
            aligned = True
        elif stage == "Waiting Operator" and not self.why_unresolved_combo.currentText():
            self.why_unresolved_combo.setCurrentText("Waiting on operator")
            aligned = True
        if aligned:
            pulse_widget(self.why_unresolved_combo, "amber", self._theme, duration_ms=420, radius=6.0)

    def _on_col_o_inputs_changed(self) -> None:
        if not self._column_o_manual_override:
            self._rebuild_column_o()

    def _on_col_o_manual_edit(self) -> None:
        self._column_o_manual_override = True

    def _rebuild_column_o(self) -> None:
        if self.btn_practice.isChecked():
            self.current_situation_input.blockSignals(True)
            self.current_situation_input.setText("")
            self.current_situation_input.blockSignals(False)
            self._refresh_guardrails()
            return
        text = build_column_o_situation(
            self.op_time_input.text(),
            self._current_stage(),
            self.action_time_input.text(),
            self.escalated_combo.currentText(),
        )
        self.current_situation_input.blockSignals(True)
        self.current_situation_input.setText(text)
        self.current_situation_input.blockSignals(False)
        self._refresh_guardrails()

    def _apply_template_variables(self, values: dict[str, str]) -> None:
        if self._syncing_templates:
            return
        self._syncing_templates = True
        try:
            if self._raw_issue_tpl:
                self.issue_summary_input.setText(render_template(self._raw_issue_tpl, values))
            if self._raw_reasoning_tpl:
                self.reasoning_edit.setPlainText(render_template(self._raw_reasoning_tpl, values))
            if self._raw_conclusion_tpl:
                self.conclusion_edit.setPlainText(render_template(self._raw_conclusion_tpl, values))
        finally:
            self._syncing_templates = False
        if self._initialized and not self._is_dirty:
            self._is_dirty = True
            self._update_case_status_pill()
        self._refresh_guardrails()

    def _toggle_optional_panel(self, checked: bool) -> None:
        t = get_tokens(self._theme)
        chevron = "chevron_down" if checked else "chevron_right"
        self.opt_toggle_btn.setIcon(make_icon(chevron, t["accent"] if checked else t["muted"], 14))
        animate_collapsible(
            self.opt_fields_widget, checked, duration_ms=170, animate=self._initialized
        )
        if checked and self._initialized:
            pulse_widget(self.opt_container, "info", self._theme, duration_ms=360, radius=8.0)

    def _update_copy_button_label(self) -> None:
        rng = "A-Z" if self.include_opt_checkbox.isChecked() else "A-P"
        set_button_base_text(self.copy_excel_btn, f"Copy Excel {rng}  [Ctrl+Enter]")
        self.range_status_lbl.setText(f"{rng} Ready")
        if self._initialized:
            pulse_widget(self.range_status_lbl, "ok", self._theme, duration_ms=360, radius=4.0)

    def _on_state_or_type_changed(self) -> None:
        is_live = self.btn_live.isChecked()
        state = self.case_state_combo.currentText()
        is_open = is_live and state in OPEN_CASE_STATES
        became_visible = is_open and not self._was_followup_visible
        self._was_followup_visible = is_open

        animate_collapsible(
            self.col_o_panel, is_live, duration_ms=175, animate=self._initialized
        )
        if not is_live:
            self.current_situation_input.blockSignals(True)
            self.current_situation_input.setText("")
            self.current_situation_input.blockSignals(False)
        elif not self.current_situation_input.text().strip() and not self._column_o_manual_override:
            self._rebuild_column_o()

        animate_collapsible(
            self.followup_panel, is_open, duration_ms=175, animate=self._initialized
        )
        self.copy_followup_btn.setEnabled(is_open)
        if is_open and not self.last_updated_input.text().strip():
            self.last_updated_input.setText(current_last_updated_brt())
        if became_visible and self._initialized:
            pulse_widget(self.followup_panel, "amber", self._theme, duration_ms=480, radius=8.0)
        self._refresh_guardrails()

    def build_case_record(self) -> CaseRecord:
        vars_map = self.variable_bar.get_values()
        is_practice = self.btn_practice.isChecked()
        return CaseRecord(
            id=self._editing_case_id,
            scenario_code=self._selected_scenario.code if self._selected_scenario else "",
            shift_date=self.shift_date_input.text().strip(),
            case_date=self.case_date_input.text().strip(),
            shift=self.shift_badge_lbl.text().strip() or self.settings.default_shift,
            team_member=self.settings.team_member,
            ticket_id=self.ticket_id_input.text().strip(),
            case_type="Practice" if is_practice else "Live",
            case_state=self.case_state_combo.currentText().strip(),
            operator_name=self.operator_combo.currentText().strip(),
            issue_summary=self.issue_summary_input.text().strip(),
            actions_taken=self.actions_combo.currentText().strip(),
            reasoning=self.reasoning_edit.toPlainText().strip(),
            conclusion=self.conclusion_edit.toPlainText().strip(),
            escalated_to=normalize_escalated_to(self.escalated_combo.currentText()),
            recorded=self.recorded_combo.currentText().strip(),
            current_situation="" if is_practice else self.current_situation_input.text().strip(),
            estimated_resolution_time="",
            operator_msg_time="" if is_practice else self.op_time_input.text().strip(),
            action_time="" if is_practice else self.action_time_input.text().strip(),
            situation_stage="" if is_practice else self._current_stage(),
            provider=self.provider_combo.currentText().strip(),
            session_or_round_id_included=self.id_inc_combo.currentText().strip(),
            time_in_utc_included=self.utc_inc_combo.currentText().strip(),
            error_text_included=self.err_inc_combo.currentText().strip(),
            operators_affected=self.ops_affected_input.text().strip(),
            scope_checked=self.scope_checked_combo.currentText().strip(),
            where_issue_sits=self.where_sits_combo.currentText().strip(),
            money_involved=self.money_combo.currentText().strip(),
            amount_eur=self.amount_eur_input.text().strip(),
            known_outcome=self.known_outcome_input.text().strip(),
            priority=self.priority_combo.currentText().strip(),
            escalate_now=self.escalate_now_combo.currentText().strip(),
            why_unresolved=self.why_unresolved_combo.currentText().strip(),
            next_action=self.next_action_input.text().strip(),
            follow_up_customer=self.fu_customer_combo.currentText().strip(),
            next_update_due=self.next_due_input.text().strip(),
            owner_next_step=self.owner_combo.currentText().strip(),
            last_updated=self.last_updated_input.text().strip(),
            player_id=vars_map.get("Player ID", ""),
            round_id=vars_map.get("Round ID", ""),
            game_name=vars_map.get("Game", ""),
        )

    def _refresh_guardrails(self) -> None:
        case = self.build_case_record()
        matches = (
            self._sheet_snapshot.find_open_by_ticket(case.ticket_id)
            if self._sheet_snapshot is not None
            else None
        )
        alerts = evaluate_case_guardrails(case, open_sheet_matches=matches)
        self.guardrail_banner.set_alerts(alerts)

    # ── Primary Actions ────────────────────────────────────────────────────

    def focus_scenario_search(self) -> None:
        self.search_input.setFocus()
        self.search_input.selectAll()
        pulse_widget(self.search_input, "ok", self._theme, duration_ms=360, radius=6.0)

    def copy_reply_for_teams(self) -> None:
        text = self.conclusion_edit.toPlainText().strip()
        if not text:
            shake_widget(self.conclusion_edit, amplitude=4.5, duration_ms=240)
            pulse_widget(self.conclusion_edit, "warn", self._theme, duration_ms=420, radius=6.0)
            flash_button_confirm(self.copy_reply_btn, "Empty Reply", kind="warn", duration_ms=1100, theme=self._theme)
            self.toastRequested.emit("Conclusion reply is empty.", "warn")
            return
        copy_plain_text(text)
        flash_button_confirm(self.copy_reply_btn, "Copied Reply", kind="ok", duration_ms=1250, theme=self._theme)
        flash_button_confirm(self.inline_copy_reply_btn, "Copied", kind="ok", duration_ms=1150, theme=self._theme)
        pulse_widget(self.conclusion_edit, "ok", self._theme, duration_ms=420, radius=6.0)
        self.toastRequested.emit("Copied Reply for Teams!", "ok")

    def copy_excel_main(self) -> None:
        case = self.build_case_record()
        include_opt = self.include_opt_checkbox.isChecked()
        rows = build_excel_main_rows([case], include_optional=include_opt)
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        rng = "A-Z" if include_opt else "A-P"
        flash_button_confirm(
            self.copy_excel_btn, f"Copied Excel {rng}", kind="ok", duration_ms=1350, theme=self._theme
        )
        self.range_status_lbl.setText(f"{rng} Copied {current_hhmm_brt()}")
        pulse_widget(self.range_status_lbl, "ok", self._theme, duration_ms=420, radius=4.0)
        if self.guardrail_banner.has_errors():
            self.guardrail_banner.pulse_attention()
            self.toastRequested.emit(
                f"Copied Excel Row ({rng}) — check active QA guardrail alert before pasting!", "warn"
            )
        else:
            self.toastRequested.emit(f"Copied Excel Row ({rng}) — paste in Column A!", "ok")

    def copy_excel_followup(self) -> None:
        case = self.build_case_record()
        if not case.is_open_live():
            shake_widget(self.case_state_combo, amplitude=4.0, duration_ms=230)
            pulse_widget(self.case_state_combo, "warn", self._theme, duration_ms=420, radius=6.0)
            self.toastRequested.emit("Follow-up (AS-AZ) applies to Open/In Progress/Pending Live cases.", "warn")
            return
        if not case.last_updated:
            case.last_updated = current_last_updated_brt()
            self.last_updated_input.setText(case.last_updated)
        rows = build_excel_followup_rows([case])
        copy_rows_to_clipboard(rows, mode=self.settings.clipboard_mode)
        flash_button_confirm(
            self.copy_followup_btn, "Copied AS-AZ", kind="ok", duration_ms=1300, theme=self._theme
        )
        pulse_widget(self.followup_panel, "amber", self._theme, duration_ms=420, radius=8.0)
        self.toastRequested.emit("Copied Follow-up (AS-AZ) — paste in Column AS!", "ok")

    def save_current_case(self) -> None:
        case = self.build_case_record()
        saved = self.db.save_case(case)
        self._editing_case_id = saved.id
        self._is_dirty = False
        self._reload_lookups()
        self._update_case_status_pill(f"Saved #{saved.id} • {current_hhmm_brt()}", "ok")
        pulse_widget(self.case_status_pill, "ok", self._theme, duration_ms=420, radius=4.0)
        flash_button_confirm(
            self.save_case_btn, f"Saved #{saved.id}", kind="ok", duration_ms=1350, theme=self._theme
        )
        self.caseSaved.emit()
        self.toastRequested.emit(
            f"Saved Case #{saved.id} ({saved.ticket_id or 'Untitled'}) to Shift Queue.", "ok"
        )

    def open_escalation_dialog(self) -> None:
        case = self.build_case_record()
        tpl = generate_escalation_template(case)
        dlg = EscalationDialog(tpl, self, theme=self._theme)
        if dlg.exec():
            flash_button_confirm(
                self.esc_tpl_btn, "Copied Esc.", kind="ok", duration_ms=1200, theme=self._theme
            )
            self.toastRequested.emit("Copied Escalation Template (Template 3) for Teams!", "ok")

    # ── AI CLI Actions (Auto-Fill from Teams Msg + Polish Reply) ───────────

    def open_ai_extract_dialog(self) -> None:
        operators = self.db.list_lookup_items("operator")
        providers = self.db.list_lookup_items("provider")
        dlg = AIExtractDialog(
            self.settings,
            self._scenarios,
            operators,
            providers,
            db=self.db,
            theme=self._theme,
            provider_override=self._ai_provider_override,
            parent=self,
        )
        if dlg.exec() and dlg.extracted_data is not None:
            self.apply_ai_extraction(
                dlg.extracted_data,
                apply_scenario=dlg.should_apply_scenario,
                apply_context_texts=dlg.should_apply_context_texts,
            )

    @staticmethod
    def _normalize_case_date(raw: str) -> str:
        text = (raw or "").strip()
        if not text:
            return ""
        # Already DD/MM/YYYY
        m_dmy = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", text)
        if m_dmy:
            d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
            if 1 <= d <= 31 and 1 <= mo <= 12:
                return f"{d:02d}/{mo:02d}/{y:04d}"
        # ISO YYYY-MM-DD or YYYY/MM/DD (e.g. Backoffice Start Date: 2026-12-18)
        m_ymd = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$", text)
        if m_ymd:
            y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
            if 1 <= d <= 31 and 1 <= mo <= 12:
                return f"{d:02d}/{mo:02d}/{y:04d}"
        return ""

    def apply_ai_extraction(
        self,
        data: dict[str, Any],
        *,
        apply_scenario: bool = True,
        apply_context_texts: bool = True,
    ) -> int:
        """Populate Quick Case fields from structured AI extraction JSON (text, context & prints)."""
        filled = 0
        scenario_applied = False
        texts_updated = False

        # Start clean from any previous AI run (no stale scenario edits carried over)
        self._pre_polish_conclusion = None
        self.ai_undo_polish_btn.hide()
        self.variable_bar.clear_values()
        self.amount_eur_input.clear()

        sc_code = str(data.get("suggested_scenario_code", "") or "").strip()
        if apply_scenario and sc_code:
            if self.apply_scenario_by_code(sc_code):
                scenario_applied = True
                filled += 1

        ticket_id = str(data.get("ticket_id", "") or "").strip()
        if ticket_id:
            self.ticket_id_input.setText(ticket_id)
            self._last_ai_ticket_id = ticket_id
            filled += 1
        elif self._last_ai_ticket_id and self.ticket_id_input.text().strip() == self._last_ai_ticket_id:
            self.ticket_id_input.clear()
            self._last_ai_ticket_id = ""

        case_date = self._normalize_case_date(str(data.get("case_date", "") or ""))
        if case_date:
            self.case_date_input.setText(case_date)
            self._last_ai_case_date = case_date
            filled += 1
        elif self._last_ai_case_date and self.case_date_input.text().strip() == self._last_ai_case_date:
            self.case_date_input.setText(current_shift_date_str())
            self._last_ai_case_date = ""

        operator_name = str(data.get("operator_name", "") or "").strip()
        if operator_name:
            self.operator_combo.setCurrentText(operator_name)
            filled += 1

        provider = str(data.get("provider", "") or "").strip()
        if provider:
            self.provider_combo.setCurrentText(provider)
            filled += 1

        case_state = str(data.get("case_state", "") or "").strip()
        if case_state in CASE_STATES:
            self.case_state_combo.setCurrentText(case_state)
            filled += 1

        actions_taken = str(data.get("actions_taken", "") or "").strip()
        if actions_taken in ACTIONS_TAKEN_OPTIONS:
            self.actions_combo.setCurrentText(actions_taken)
            filled += 1

        escalated_to = normalize_escalated_to(str(data.get("escalated_to", "") or ""))
        if escalated_to:
            self.escalated_combo.setCurrentText(escalated_to)
            filled += 1
        elif case_state == "Closed" and not scenario_applied:
            self.escalated_combo.setCurrentText("")

        where_sits = str(data.get("where_issue_sits", "") or "").strip()
        if where_sits in WHERE_ISSUE_SITS_OPTIONS and where_sits:
            self.where_sits_combo.setCurrentText(where_sits)
            filled += 1

        # Align Column O stage gently when context dictates Closed vs Escalated
        if case_state == "Closed" and "Resolved" in self._stage_buttons:
            self._stage_buttons["Resolved"].setChecked(True)
        elif escalated_to:
            if escalated_to == "Internal Team (Alex / Genimir / Pedro)":
                if "Internal" in self._stage_buttons:
                    self._stage_buttons["Internal"].setChecked(True)
            elif "Provider" in self._stage_buttons:
                self._stage_buttons["Provider"].setChecked(True)

        op_time = str(data.get("operator_msg_time", "") or "").strip()
        if re.match(r"^\d{1,2}:\d{2}$", op_time):
            self._column_o_manual_override = False
            self.op_time_input.setText(op_time.zfill(5))
            filled += 1
        if not self._column_o_manual_override:
            self._rebuild_column_o()

        var_updates = [
            ("Player ID", str(data.get("player_id", "") or "").strip()),
            ("Round ID", str(data.get("round_id", "") or "").strip()),
            ("Game", str(data.get("game_name", "") or "").strip()),
        ]
        vars_changed = False
        for key, val in var_updates:
            if val:
                self.variable_bar.set_value(key, val, emit=False)
                filled += 1
                vars_changed = True
        if vars_changed:
            self._apply_template_variables(self.variable_bar.get_values())

        amount_eur = str(data.get("amount_eur", "") or "").strip()
        if amount_eur:
            self.amount_eur_input.setText(amount_eur)
            filled += 1

        money_inv = str(data.get("money_involved", "") or "").strip()
        if money_inv in ("Yes", "No"):
            self.money_combo.setCurrentText(money_inv)
            filled += 1

        next_action = str(data.get("next_action", "") or "").strip()
        if next_action:
            self.next_action_input.setText(next_action)
            filled += 1

        issue_summary = str(data.get("issue_summary", "") or "").strip()
        if issue_summary and (not scenario_applied or not self.issue_summary_input.text().strip()):
            self.issue_summary_input.setText(issue_summary)
            filled += 1
            texts_updated = True

        if apply_context_texts:
            reasoning = str(data.get("reasoning", "") or "").strip()
            if reasoning:
                self.reasoning_edit.setPlainText(reasoning)
                filled += 1
                texts_updated = True

            conclusion_draft = str(data.get("conclusion_draft", "") or "").strip()
            if conclusion_draft:
                prev_conc = self.conclusion_edit.toPlainText().strip()
                if prev_conc:
                    self._pre_polish_conclusion = prev_conc
                    self.ai_undo_polish_btn.show()
                self.conclusion_edit.setPlainText(conclusion_draft)
                filled += 1
                texts_updated = True

        if filled > 0:
            self._is_dirty = True
            self._update_case_status_pill()
            self._refresh_guardrails()
            flash_button_confirm(
                self.ai_autofill_btn,
                f"Filled {filled}",
                kind="ok",
                duration_ms=1350,
                theme=self._theme,
            )
            pulse_widget(self.mand_panel, "ok", self._theme, duration_ms=440, radius=8.0)
            pulse_widget(self.variable_bar, "ok", self._theme, duration_ms=440, radius=8.0)
            if scenario_applied or texts_updated:
                pulse_widget(self.text_panel, "ok", self._theme, duration_ms=440, radius=8.0)
            sc_note = f" + scenario {sc_code}" if scenario_applied else ""
            self.toastRequested.emit(f"AI Auto-Fill populated {filled} field(s){sc_note}!", "ok")
        else:
            self.toastRequested.emit("AI Auto-Fill did not detect any fields to populate.", "warn")
        return filled

    def _tick_polish_dots(self) -> None:
        self._polish_dot_phase = (self._polish_dot_phase + 1) % 4
        dots = "." * max(1, self._polish_dot_phase)
        self.ai_polish_btn.setText(f"Polishing{dots}")

    def polish_reply_with_ai(self) -> None:
        if self._polish_worker is not None and self._polish_worker.isRunning():
            return

        draft = self.conclusion_edit.toPlainText().strip()
        if not draft:
            shake_widget(self.conclusion_edit, amplitude=4.5, duration_ms=240)
            pulse_widget(self.conclusion_edit, "warn", self._theme, duration_ms=400, radius=6.0)
            flash_button_confirm(
                self.ai_polish_btn, "Empty Draft", kind="warn", duration_ms=1050, theme=self._theme
            )
            self.toastRequested.emit("Write or select a Conclusion reply draft first.", "warn")
            return

        provider = self._ai_provider_override or create_ai_provider(self.settings, timeout_seconds=45)
        if not provider.is_available():
            shake_widget(self.ai_polish_btn, amplitude=4.0, duration_ms=230)
            flash_button_confirm(
                self.ai_polish_btn, "CLI Missing", kind="warn", duration_ms=1200, theme=self._theme
            )
            self.toastRequested.emit(
                "AI CLI not found on PATH — configure it in Scenarios & Settings > AI Connector.",
                "warn",
            )
            return

        self._pre_polish_candidate = draft
        learned_rules = (
            self.db.list_learned_rules(active_only=True)
            if self.settings.ai_use_sheet_memory
            else []
        )
        req = build_polish_reply_request(
            draft,
            issue_summary=self.issue_summary_input.text().strip(),
            case_state=self.case_state_combo.currentText().strip(),
            operator_name=self.operator_combo.currentText().strip(),
            escalated_to=normalize_escalated_to(self.escalated_combo.currentText()),
            learned_rules=learned_rules,
        )

        self.ai_polish_btn.setEnabled(False)
        self._polish_dot_phase = 1
        self.ai_polish_btn.setText("Polishing.")
        self._polish_dot_timer.start()

        self._polish_worker = AIWorker(provider, req, self)
        self._polish_worker.completed.connect(self._on_polish_completed)
        self._polish_worker.start()

    def _on_polish_completed(self, response: AIResponse) -> None:
        if not shiboken6.isValid(self):
            return
        self._polish_dot_timer.stop()
        self.ai_polish_btn.setEnabled(True)
        set_button_base_text(self.ai_polish_btn, "AI Polish")
        self.ai_polish_btn.setText("AI Polish")

        if not response.ok or not response.text.strip():
            err = response.error or "AI CLI returned an empty reply."
            flash_button_confirm(
                self.ai_polish_btn, "AI Error", kind="warn", duration_ms=1300, theme=self._theme
            )
            self.toastRequested.emit(f"AI Polish failed: {err}", "error")
            return

        self._pre_polish_conclusion = getattr(self, "_pre_polish_candidate", None)
        self.conclusion_edit.setPlainText(response.text.strip())
        self.ai_undo_polish_btn.show()
        self._refresh_guardrails()
        pulse_widget(self.conclusion_edit, "ok", self._theme, duration_ms=460, radius=6.0)
        flash_button_confirm(
            self.ai_polish_btn, "Polished", kind="ok", duration_ms=1350, theme=self._theme
        )
        cli_lbl = response.raw_metadata.get("cli", "AI")
        dur_lbl = f" ({response.duration_seconds:.1f}s)" if response.duration_seconds is not None else ""
        self.toastRequested.emit(
            f"Polished reply via {cli_lbl}{dur_lbl} — click Undo to revert.", "ok"
        )

    def undo_polish_reply(self) -> None:
        if self._pre_polish_conclusion is None:
            return
        self.conclusion_edit.setPlainText(self._pre_polish_conclusion)
        self._pre_polish_conclusion = None
        self.ai_undo_polish_btn.hide()
        self._refresh_guardrails()
        pulse_widget(self.conclusion_edit, "info", self._theme, duration_ms=380, radius=6.0)
        self.toastRequested.emit("Restored original reply draft.", "info")

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._polish_dot_timer.stop()
        if self._polish_worker is not None and self._polish_worker.isRunning():
            try:
                self._polish_worker.completed.disconnect(self._on_polish_completed)
            except RuntimeError:
                pass
            self._polish_worker.wait(500)
        super().closeEvent(event)
