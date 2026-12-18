"""Tela 2 — Triage & Runbook Assistant (faithful to Stitch triage-guides.png)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.db.models import DiagnosticItem, GlossaryEntry
from app.db.seed import get_diagnostic_items, get_glossary_entries
from app.services.clipboard_excel import copy_plain_text
from app.services.guardrails import _parse_amount
from app.services.template_engine import (
    build_step0_first_reply,
    convert_brt_to_utc,
    convert_utc_to_brt,
    current_hhmm_brt,
)
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget
from app.ui.theme import get_tokens
from app.ui.widgets.flow_layout import FlowLayout, SplitFlowLayout, make_flow_group


class TriageGuideView(QWidget):
    """Interactive Log Diagnostic Tree + BRT/UTC Converter + Step 0 Builder + Share Policy + Glossary."""

    applyScenarioRequested = Signal(str)
    toastRequested = Signal(str, str)

    def __init__(self, theme: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._diagnostics: list[DiagnosticItem] = get_diagnostic_items()
        self._glossary: list[GlossaryEntry] = get_glossary_entries()
        self._active_playbook = "Game Round Issues"
        self._selected_diag: DiagnosticItem | None = None
        self._convert_direction = "brt_to_utc"
        self._ui_ready = False
        self._last_evo_eligible: bool | None = None

        self._build_ui()
        self._populate_symptoms()
        self._update_time_conversion()
        self._update_step0_preview()
        self._update_evo_check()
        self._render_glossary()
        self._apply_static_theme_styles()
        self._ui_ready = True

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_lbl = QLabel("Triage & Runbook Assistant")
        t_lbl.setProperty("role", "pageTitle")
        t_lbl.setMinimumWidth(0)
        sub_lbl = QLabel(
            "Interactive diagnostics from Game Launch, Game Round, and Round Check runbooks"
        )
        sub_lbl.setProperty("role", "pageSubtitle")
        sub_lbl.setWordWrap(True)
        sub_lbl.setMinimumWidth(0)
        sub_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addWidget(t_lbl)
        title_col.addWidget(sub_lbl)
        hdr.addLayout(title_col, 1)

        self.runbook_badge = QLabel("L1 NOC RUNBOOKS")
        self.runbook_badge.setProperty("mono", True)
        hdr.addWidget(self.runbook_badge, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(hdr)

        # Sub-tabs: Diagnostics & Tools | Company Glossary
        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(0)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        # ── Tab 1: Log Diagnostics & Utility Stack ──
        diag_tab = QWidget()
        diag_outer = QVBoxLayout(diag_tab)
        diag_outer.setContentsMargins(0, 10, 0, 0)
        diag_outer.setSpacing(0)

        self.diag_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.diag_splitter.setHandleWidth(4)
        self.diag_splitter.setChildrenCollapsible(False)
        diag_outer.addWidget(self.diag_splitter, 1)

        # Left Column (~58%): Interactive Log Diagnostic Tree
        left_panel = QFrame()
        left_panel.setProperty("panel", True)
        left_panel.setMinimumWidth(0)
        left_l = QVBoxLayout(left_panel)
        left_l.setContentsMargins(14, 14, 14, 14)
        left_l.setSpacing(10)

        pb_row = FlowLayout(h_spacing=6, v_spacing=6, fill_single_row=True)
        self._pb_group = QButtonGroup(self)
        self._pb_group.setExclusive(True)
        for pb in ("Game Launch Issues", "Game Round Issues", "Game Round Check Request"):
            btn = QPushButton(pb)
            btn.setCheckable(True)
            btn.setProperty("chip", True)
            if pb == self._active_playbook:
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, p=pb: self._select_playbook(p))
            self._pb_group.addButton(btn)
            pb_row.addWidget(btn)
        left_l.addLayout(pb_row)

        sym_lbl = QLabel("WHAT DO YOU SEE IN BACKOFFICE LOGS?")
        sym_lbl.setProperty("role", "sectionLabel")
        sym_lbl.setWordWrap(True)
        sym_lbl.setMinimumWidth(0)
        left_l.addWidget(sym_lbl)

        self.symptom_list = QListWidget()
        self.symptom_list.setSpacing(3)
        self.symptom_list.setWordWrap(True)
        self.symptom_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.symptom_list.setMinimumHeight(140)
        self.symptom_list.setMinimumWidth(0)
        self.symptom_list.currentItemChanged.connect(self._on_symptom_selected)
        left_l.addWidget(self.symptom_list, 1)

        # Diagnosis Output Card
        self.diag_card = QFrame()
        self.diag_card.setProperty("panel", True)
        self.diag_card.setMinimumWidth(0)
        dc_l = QVBoxLayout(self.diag_card)
        dc_l.setContentsMargins(12, 12, 12, 12)
        dc_l.setSpacing(8)

        badges_row = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=4)
        self.side_badge = QLabel("Probable Side: Operator Side")
        self.tag_badge = QLabel("Tag")
        self.runbook_id_lbl = QLabel("RUNBOOK: GR-01")
        self.runbook_id_lbl.setProperty("mono", True)
        self.runbook_id_lbl.setProperty("role", "hint")
        badges_row.addWidget(
            make_flow_group(self.side_badge, self.tag_badge, h_spacing=6, v_spacing=4)
        )
        badges_row.addWidget(self.runbook_id_lbl)
        dc_l.addLayout(badges_row)

        ns_title = QLabel("Next Steps & Evidence to Gather")
        ns_title.setStyleSheet("font-weight: 600; font-size: 13px;")
        ns_title.setWordWrap(True)
        ns_title.setMinimumWidth(0)
        dc_l.addWidget(ns_title)

        self.steps_lbl = QLabel("")
        self.steps_lbl.setWordWrap(True)
        self.steps_lbl.setMinimumWidth(0)
        self.steps_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.steps_lbl.setStyleSheet("font-size: 12.5px; line-height: 1.45;")
        dc_l.addWidget(self.steps_lbl)

        self.rule_box = QLabel("")
        self.rule_box.setWordWrap(True)
        self.rule_box.setMinimumWidth(0)
        self.rule_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        dc_l.addWidget(self.rule_box)

        cta_row = QHBoxLayout()
        cta_row.addStretch()
        self.apply_scenario_btn = QPushButton("  Apply Scenario to Quick Case")
        self.apply_scenario_btn.setProperty("variant", "primary")
        self.apply_scenario_btn.setMinimumHeight(34)
        self.apply_scenario_btn.clicked.connect(self._emit_apply_scenario)
        cta_row.addWidget(self.apply_scenario_btn)
        dc_l.addLayout(cta_row)

        left_l.addWidget(self.diag_card)
        self.diag_splitter.addWidget(left_panel)

        # Right Column (~42%): Utility Reference Stack inside scroll
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setMinimumWidth(0)
        right_wrap = QWidget()
        right_wrap.setMinimumWidth(0)
        right_wrap.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right_l = QVBoxLayout(right_wrap)
        right_l.setContentsMargins(0, 0, 2, 0)
        right_l.setSpacing(10)

        # Card 1: Backoffice Time Converter (BRT <-> UTC)
        time_card = QFrame()
        time_card.setProperty("panel", True)
        time_card.setMinimumWidth(0)
        tc_l = QVBoxLayout(time_card)
        tc_l.setContentsMargins(12, 12, 12, 12)
        tc_l.setSpacing(8)

        tc_hdr = QHBoxLayout()
        tc_hdr.setSpacing(6)
        tc_title = QLabel("Backoffice Time Converter")
        tc_title.setStyleSheet("font-weight: 600; font-size: 13.5px;")
        tc_title.setWordWrap(True)
        tc_title.setMinimumWidth(0)
        tc_hdr.addWidget(tc_title, 1)
        self.flip_tz_btn = QPushButton("BRT -> UTC")
        self.flip_tz_btn.setProperty("chip", True)
        self.flip_tz_btn.clicked.connect(self._flip_tz_direction)
        tc_hdr.addWidget(self.flip_tz_btn)
        tc_l.addLayout(tc_hdr)

        tz_in_row = QHBoxLayout()
        tz_in_row.setSpacing(6)
        self.tz_input = QLineEdit(current_hhmm_brt())
        self.tz_input.setMinimumWidth(0)
        self.tz_input.setClearButtonEnabled(True)
        self.tz_input.setProperty("mono", True)
        self.tz_input.setPlaceholderText("HH:MM or DD/MM/YYYY HH:MM")
        self.tz_input.textChanged.connect(self._update_time_conversion)
        self.tz_now_btn = QPushButton("Now")
        self.tz_now_btn.clicked.connect(self._set_tz_now)
        tz_in_row.addWidget(self.tz_input, 1)
        tz_in_row.addWidget(self.tz_now_btn)
        tc_l.addLayout(tz_in_row)

        tz_out_row = QHBoxLayout()
        tz_out_row.setSpacing(8)
        self.tz_output_lbl = QLabel("00:00 UTC")
        self.tz_output_lbl.setMinimumWidth(0)
        self.tz_output_lbl.setProperty("mono", True)
        self.copy_utc_btn = QPushButton("Copy")
        self.copy_utc_btn.clicked.connect(self._copy_converted_time)
        tz_out_row.addWidget(self.tz_output_lbl, 1)
        tz_out_row.addWidget(self.copy_utc_btn)
        tc_l.addLayout(tz_out_row)
        right_l.addWidget(time_card)

        # Card 2: Quick First Reply (Step 0 Missing Info Builder)
        step0_card = QFrame()
        step0_card.setProperty("panel", True)
        step0_card.setMinimumWidth(0)
        s0_l = QVBoxLayout(step0_card)
        s0_l.setContentsMargins(12, 12, 12, 12)
        s0_l.setSpacing(8)

        s0_hdr = QHBoxLayout()
        s0_hdr.setSpacing(6)
        s0_t = QLabel("Quick First Reply (Missing Info)")
        s0_t.setStyleSheet("font-weight: 600; font-size: 13.5px;")
        s0_t.setWordWrap(True)
        s0_t.setMinimumWidth(0)
        s0_tag = QLabel("STEP 0")
        s0_tag.setProperty("mono", True)
        s0_tag.setProperty("role", "hint")
        s0_hdr.addWidget(s0_t, 1)
        s0_hdr.addWidget(s0_tag)
        s0_l.addLayout(s0_hdr)

        chk_flow = FlowLayout(h_spacing=10, v_spacing=4)
        self._step0_checks: list[tuple[QCheckBox, str]] = []
        items = [
            ("Player / Round / Session ID", "a player, round, or session reference", True),
            ("Game Name && ID", "the game name and ID", True),
            ("Exact Time && Timezone", "the exact time and time zone", False),
            ("Error Message / Screenshot", "any error message or screenshot", True),
        ]
        for label, phrase, checked in items:
            cb = QCheckBox(label)
            cb.setChecked(checked)
            cb.toggled.connect(self._update_step0_preview)
            chk_flow.addWidget(cb)
            self._step0_checks.append((cb, phrase))
        s0_l.addLayout(chk_flow)

        self.step0_preview = QPlainTextEdit()
        self.step0_preview.setMinimumWidth(0)
        self.step0_preview.setFixedHeight(96)
        s0_l.addWidget(self.step0_preview)

        s0_btn_row = QHBoxLayout()
        s0_btn_row.addStretch()
        self.copy_s0_btn = QPushButton("Copy First Reply")
        self.copy_s0_btn.clicked.connect(self._copy_step0)
        s0_btn_row.addWidget(self.copy_s0_btn)
        s0_l.addLayout(s0_btn_row)
        right_l.addWidget(step0_card)

        # Card 3: Share Policy & Evolution 5k Rule
        pol_card = QFrame()
        pol_card.setProperty("panel", True)
        pol_card.setMinimumWidth(0)
        pol_l = QVBoxLayout(pol_card)
        pol_l.setContentsMargins(12, 12, 12, 12)
        pol_l.setSpacing(8)

        pol_title = QLabel("Share Policy & Evolution 5k Rule")
        pol_title.setStyleSheet("font-weight: 600; font-size: 13.5px;")
        pol_title.setWordWrap(True)
        pol_title.setMinimumWidth(0)
        pol_l.addWidget(pol_title)

        share_grid = QGridLayout()
        share_grid.setSpacing(8)
        share_grid.setColumnStretch(0, 1)
        share_grid.setColumnStretch(1, 1)
        allow_box = QLabel(
            "<b>Allowed to Share with Operator</b><br>"
            "• Operator Request<br>"
            "• Operator Response<br>"
            "• Hand History (if available)"
        )
        allow_box.setWordWrap(True)
        allow_box.setMinimumWidth(0)
        allow_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        allow_box.setStyleSheet(
            "background-color: rgba(16,185,129,0.08); border: 1px solid rgba(16,185,129,0.3); "
            "border-radius: 6px; padding: 8px; font-size: 12px;"
        )
        deny_box = QLabel(
            "<b>Never Share with Operator</b><br>"
            "• Provider Request<br>"
            "• Provider Response<br>"
            "• Full Log / Internal Player ID"
        )
        deny_box.setWordWrap(True)
        deny_box.setMinimumWidth(0)
        deny_box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        deny_box.setStyleSheet(
            "background-color: rgba(224,90,90,0.08); border: 1px solid rgba(224,90,90,0.3); "
            "border-radius: 6px; padding: 8px; font-size: 12px;"
        )
        share_grid.addWidget(allow_box, 0, 0)
        share_grid.addWidget(deny_box, 0, 1)
        pol_l.addLayout(share_grid)

        evo_lbl = QLabel("EVOLUTION 30-DAY NET WIN CHECK (EUR / USD)")
        evo_lbl.setProperty("role", "fieldLabel")
        evo_lbl.setWordWrap(True)
        evo_lbl.setMinimumWidth(0)
        pol_l.addWidget(evo_lbl)

        evo_row = QHBoxLayout()
        evo_row.setSpacing(8)
        self.evo_amount_input = QLineEdit("3450")
        self.evo_amount_input.setProperty("mono", True)
        self.evo_amount_input.setFixedWidth(96)
        self.evo_amount_input.textChanged.connect(self._update_evo_check)
        self.evo_status_lbl = QLabel("")
        self.evo_status_lbl.setWordWrap(True)
        self.evo_status_lbl.setMinimumWidth(0)
        self.evo_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        evo_row.addWidget(self.evo_amount_input)
        evo_row.addWidget(self.evo_status_lbl, 1)
        pol_l.addLayout(evo_row)

        right_l.addWidget(pol_card)
        right_l.addStretch()

        right_scroll.setWidget(right_wrap)
        self.diag_splitter.addWidget(right_scroll)
        self.diag_splitter.setStretchFactor(0, 6)
        self.diag_splitter.setStretchFactor(1, 4)
        self.diag_splitter.setSizes([580, 420])

        self.tabs.addTab(diag_tab, "Log Diagnostics && Tools")

        # ── Tab 2: Company Glossary ──
        glos_tab = QWidget()
        glos_l = QVBoxLayout(glos_tab)
        glos_l.setContentsMargins(0, 10, 0, 0)
        glos_l.setSpacing(8)

        glos_search_row = QHBoxLayout()
        glos_search_row.setSpacing(8)
        self.glossary_search = QLineEdit()
        self.glossary_search.setMinimumWidth(0)
        self.glossary_search.setClearButtonEnabled(True)
        self.glossary_search.setPlaceholderText("Search glossary terms (e.g., GGR, Skin, DPG, Route, getAccount, Rollback)...")
        self.glossary_search.textChanged.connect(self._render_glossary)
        glos_search_row.addWidget(self.glossary_search, 1)

        self.glossary_count_lbl = QLabel("")
        self.glossary_count_lbl.setProperty("mono", True)
        self.glossary_count_lbl.setProperty("role", "hint")
        glos_search_row.addWidget(self.glossary_count_lbl)
        glos_l.addLayout(glos_search_row)

        glos_chips = FlowLayout(h_spacing=5, v_spacing=5)
        self._glos_section = "All"
        self._glos_group = QButtonGroup(self)
        self._glos_group.setExclusive(True)
        for sec in ("All", "The Business", "Products & Games", "Platform & Tools", "Internal Codes"):
            b = QPushButton(sec.replace("&", "&&"))
            b.setCheckable(True)
            b.setProperty("chip", True)
            if sec == "All":
                b.setChecked(True)
            b.clicked.connect(lambda checked, s=sec: self._select_glossary_section(s))
            self._glos_group.addButton(b)
            glos_chips.addWidget(b)
        glos_l.addLayout(glos_chips)

        self.glossary_scroll = QScrollArea()
        self.glossary_scroll.setWidgetResizable(True)
        self.glossary_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.glossary_scroll.setMinimumWidth(0)
        self.glossary_container = QWidget()
        self.glossary_container.setMinimumWidth(0)
        self.glossary_container.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.glossary_layout = QVBoxLayout(self.glossary_container)
        self.glossary_layout.setContentsMargins(0, 0, 4, 0)
        self.glossary_layout.setSpacing(6)
        self.glossary_scroll.setWidget(self.glossary_container)
        glos_l.addWidget(self.glossary_scroll, 1)

        self.tabs.addTab(glos_tab, "Company Glossary")

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        w = self.width()
        if hasattr(self, "diag_splitter"):
            want = Qt.Orientation.Horizontal if w >= 860 else Qt.Orientation.Vertical
            if self.diag_splitter.orientation() != want:
                self.diag_splitter.setOrientation(want)
                if want == Qt.Orientation.Horizontal:
                    self.diag_splitter.setSizes([max(360, int(w * 0.56)), max(300, int(w * 0.44))])
                else:
                    h = max(460, self.height())
                    self.diag_splitter.setSizes([int(h * 0.52), int(h * 0.48)])

    # ── Behavior ───────────────────────────────────────────────────────────

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self._apply_static_theme_styles()
        if self._selected_diag:
            self._render_diagnosis(self._selected_diag, pulse=False)
        self._update_evo_check()
        self._render_glossary()

    def _apply_static_theme_styles(self) -> None:
        t = get_tokens(self._theme)
        self.runbook_badge.setStyleSheet(
            f"border: 1px solid {t['border']}; border-radius: 5px; padding: 4px 9px; "
            f"font-size: 11px; color: {t['muted']}; background-color: {t['panel']};"
        )
        self.tz_output_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {t['accent']}; padding: 6px 10px; "
            f"border: 1px solid {t['border']}; border-radius: 6px; background-color: {t['control']};"
        )
        self.apply_scenario_btn.setIcon(make_icon("arrow_right", t["accent_ink"], 14))
        self.copy_utc_btn.setIcon(make_icon("copy", t["ink"], 13))
        self.copy_s0_btn.setIcon(make_icon("copy", t["ink"], 13))

    def _on_tab_changed(self, idx: int) -> None:
        if self._ui_ready:
            w = self.tabs.widget(idx)
            if w is not None:
                animate_fade_in(w, duration_ms=125, start_opacity=0.66)

    def _select_playbook(self, playbook: str) -> None:
        self._active_playbook = playbook
        self._populate_symptoms()

    def _populate_symptoms(self) -> None:
        self.symptom_list.clear()
        items = [d for d in self._diagnostics if d.playbook == self._active_playbook]
        for diag in items:
            it = QListWidgetItem(diag.symptom)
            it.setData(Qt.ItemDataRole.UserRole, diag.id)
            self.symptom_list.addItem(it)
        if items:
            self.symptom_list.setCurrentRow(0)
            self._render_diagnosis(items[0], pulse=self._ui_ready)

    def _on_symptom_selected(
        self, current: QListWidgetItem | None, previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        diag_id = current.data(Qt.ItemDataRole.UserRole)
        diag = next((d for d in self._diagnostics if d.id == diag_id), None)
        if diag:
            self._render_diagnosis(diag, pulse=self._ui_ready)

    def _render_diagnosis(self, diag: DiagnosticItem, *, pulse: bool = False) -> None:
        self._selected_diag = diag
        t = get_tokens(self._theme)

        if "Provider" in diag.probable_side:
            s_fg, s_bg, s_bd, pulse_kind = t["amber"], t["amber_bg"], t["amber_border"], "amber"
        elif "Games Valley" in diag.probable_side or "Unclear" in diag.probable_side:
            s_fg, s_bg, s_bd, pulse_kind = t["crimson"], t["crimson_bg"], t["crimson_border"], "crimson"
        else:
            s_fg, s_bg, s_bd, pulse_kind = t["sky"], t["sky_bg"], t["sky_border"], "sky"

        self.side_badge.setText(f"Probable Side: {diag.probable_side}")
        self.side_badge.setStyleSheet(
            f"background-color: {s_bg}; color: {s_fg}; border: 1px solid {s_bd}; "
            "border-radius: 5px; padding: 3px 8px; font-size: 11.5px; font-weight: 600;"
        )
        self.tag_badge.setText(diag.tag)
        self.tag_badge.setStyleSheet(
            f"background-color: {t['control']}; color: {t['muted']}; border: 1px solid {t['border']}; "
            "border-radius: 5px; padding: 3px 8px; font-size: 11.5px;"
        )
        self.runbook_id_lbl.setText(f"RUNBOOK: {diag.id}")

        bullets = "<br>".join(f"• {step}" for step in diag.next_steps)
        self.steps_lbl.setText(bullets)

        self.rule_box.setText(f"Rule: {diag.escalation_rule}")
        self.rule_box.setStyleSheet(
            f"background-color: {t['amber_bg']}; color: {t['amber']}; "
            f"border: 1px solid {t['amber_border']}; border-left: 3px solid {t['amber']}; "
            "border-radius: 6px; padding: 8px 10px; font-size: 12px; font-weight: 500;"
        )
        if pulse:
            pulse_widget(self.diag_card, pulse_kind, self._theme, duration_ms=360, radius=8.0)

    def _emit_apply_scenario(self) -> None:
        if self._selected_diag:
            flash_button_confirm(
                self.apply_scenario_btn, "Applied!", kind="ok", duration_ms=900, theme=self._theme
            )
            self.applyScenarioRequested.emit(self._selected_diag.suggested_scenario_code)

    # ── Time Converter ──

    def _flip_tz_direction(self) -> None:
        if self._convert_direction == "brt_to_utc":
            self._convert_direction = "utc_to_brt"
            self.flip_tz_btn.setText("UTC -> BRT")
        else:
            self._convert_direction = "brt_to_utc"
            self.flip_tz_btn.setText("BRT -> UTC")
        self._update_time_conversion()
        pulse_widget(self.tz_output_lbl, "info", self._theme, duration_ms=360, radius=6.0)

    def _set_tz_now(self) -> None:
        self.tz_input.setText(current_hhmm_brt())
        self._update_time_conversion()
        flash_button_confirm(self.tz_now_btn, "Set", kind="ok", duration_ms=900, theme=self._theme)
        pulse_widget(self.tz_input, "ok", self._theme, duration_ms=340, radius=6.0)
        pulse_widget(self.tz_output_lbl, "ok", self._theme, duration_ms=380, radius=6.0)

    def _update_time_conversion(self) -> None:
        raw = self.tz_input.text().strip()
        if not raw:
            self.tz_output_lbl.setText("--:--")
            return
        if self._convert_direction == "brt_to_utc":
            res = convert_brt_to_utc(raw)
        else:
            res = convert_utc_to_brt(raw)
        self.tz_output_lbl.setText(res)

    def _copy_converted_time(self) -> None:
        copy_plain_text(self.tz_output_lbl.text())
        flash_button_confirm(self.copy_utc_btn, "Copied", kind="ok", duration_ms=1150, theme=self._theme)
        pulse_widget(self.tz_output_lbl, "ok", self._theme, duration_ms=380, radius=6.0)
        self.toastRequested.emit(f"Copied timestamp: {self.tz_output_lbl.text()}", "ok")

    # ── Step 0 Builder ──

    def _update_step0_preview(self) -> None:
        checked_phrases = [phrase for cb, phrase in self._step0_checks if cb.isChecked()]
        self.step0_preview.setPlainText(build_step0_first_reply(checked_phrases))
        if self._ui_ready:
            pulse_widget(self.step0_preview, "info", self._theme, duration_ms=320, radius=6.0)

    def _copy_step0(self) -> None:
        copy_plain_text(self.step0_preview.toPlainText().strip())
        flash_button_confirm(
            self.copy_s0_btn, "Copied Reply", kind="ok", duration_ms=1200, theme=self._theme
        )
        pulse_widget(self.step0_preview, "ok", self._theme, duration_ms=400, radius=6.0)
        self.toastRequested.emit("Copied Step 0 First Reply for Teams!", "ok")

    # ── Evolution 5k Checker ──

    def _update_evo_check(self) -> None:
        t = get_tokens(self._theme)
        amt = _parse_amount(self.evo_amount_input.text())
        if amt is None:
            self._last_evo_eligible = None
            self.evo_status_lbl.setText("Enter 30-day cumulative net win (EUR/USD)")
            self.evo_status_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 12px;")
            return
        eligible = amt >= 5000
        crossed = self._last_evo_eligible is not None and self._last_evo_eligible != eligible
        self._last_evo_eligible = eligible
        if eligible:
            self.evo_status_lbl.setText(
                f"{amt:,.2f} >= 5,000 — Eligible! Escalate to Evolution Risk Team."
            )
            self.evo_status_lbl.setStyleSheet(
                f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                f"border: 1px solid {t['accent_border']}; border-radius: 5px; padding: 5px 8px; font-size: 12px; font-weight: 600;"
            )
        else:
            self.evo_status_lbl.setText(
                f"{amt:,.2f} < 5,000 — Below threshold. Do NOT escalate to Evolution."
            )
            self.evo_status_lbl.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 5px; padding: 5px 8px; font-size: 12px; font-weight: 600;"
            )
        if crossed and self._ui_ready:
            pulse_widget(
                self.evo_status_lbl,
                "ok" if eligible else "amber",
                self._theme,
                duration_ms=420,
                radius=5.0,
            )

    # ── Company Glossary ──

    def _select_glossary_section(self, sec: str) -> None:
        self._glos_section = sec
        self._render_glossary()

    def _render_glossary(self) -> None:
        while self.glossary_layout.count():
            item = self.glossary_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        q = self.glossary_search.text().strip().lower()
        t = get_tokens(self._theme)
        shown = 0
        for entry in self._glossary:
            if self._glos_section != "All" and entry.section != self._glos_section:
                continue
            if q and q not in f"{entry.term} {entry.meaning} {entry.section}".lower():
                continue

            shown += 1
            card = QFrame()
            card.setProperty("panel", True)
            card.setMinimumWidth(0)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(3)

            row = QHBoxLayout()
            row.setSpacing(8)
            term_lbl = QLabel(entry.term)
            term_lbl.setWordWrap(True)
            term_lbl.setMinimumWidth(0)
            term_lbl.setStyleSheet("font-weight: 600; font-size: 13px;")
            sec_lbl = QLabel(entry.section)
            sec_lbl.setStyleSheet(
                f"color: {t['muted']}; background-color: {t['control']}; "
                "border-radius: 4px; padding: 1px 6px; font-size: 10.5px;"
            )
            row.addWidget(term_lbl, 1)
            row.addWidget(sec_lbl, 0, Qt.AlignmentFlag.AlignTop)
            cl.addLayout(row)

            desc = QLabel(entry.meaning)
            desc.setWordWrap(True)
            desc.setMinimumWidth(0)
            desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            desc.setStyleSheet(f"color: {t['muted']}; font-size: 12.5px;")
            cl.addWidget(desc)
            self.glossary_layout.addWidget(card)

        self.glossary_count_lbl.setText(f"{shown}/{len(self._glossary)}")
        self.glossary_layout.addStretch()
