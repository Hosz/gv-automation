"""Interactive human-in-the-loop dialog for AI Sheet Learning & Continuous Feedback."""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.db.database import Database
from app.db.models import AIFeedbackRun, AppSettings, KnowledgeCase
from app.services.ai.base import AIProvider, AIResponse
from app.services.ai.tasks import build_sheet_learning_request
from app.services.ai.worker import AIWorker, create_ai_provider
from app.services.sheet_learning import (
    SheetInsights,
    apply_learning_selections,
    compute_sheet_insights,
    select_rows_for_learning,
    validate_suggested_scenario,
)
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens


class AILearnDialog(QDialog):
    """Analyze synced Backlog Cases with AI and selectively apply approved knowledge to SQLite."""

    def __init__(
        self,
        db: Database,
        settings: AppSettings,
        *,
        source_label: str = "Backlog Cases",
        theme: str = "dark",
        provider_override: AIProvider | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._settings = settings
        self._source_label = source_label
        self._theme = theme
        self._provider_override = provider_override
        self._insights: SheetInsights = compute_sheet_insights(db)
        self._mode = "delta" if self._insights.unanalyzed_rows > 0 else "recent"
        self._worker: AIWorker | None = None
        self._dot_phase = 0

        self._analyzed_rows: list[KnowledgeCase] = []
        self._ai_result: dict[str, Any] | None = None
        self._applied_run: AIFeedbackRun | None = None

        self._new_sc_checks: list[tuple[QCheckBox, dict[str, Any]]] = []
        self._imp_sc_checks: list[tuple[QCheckBox, dict[str, Any]]] = []
        self._rule_checks: list[tuple[QCheckBox, dict[str, Any]]] = []
        self._op_checks: list[tuple[QCheckBox, str]] = []
        self._prov_checks: list[tuple[QCheckBox, str]] = []

        self.setWindowTitle("AI Sheet Learning — Continuous Feedback Loop")
        self.resize(840, 740)

        self._dot_timer = QTimer(self)
        self._dot_timer.setInterval(340)
        self._dot_timer.timeout.connect(self._tick_loading_label)

        self._build_ui()
        self._refresh_insights_banner()

    @property
    def ai_result(self) -> dict[str, Any] | None:
        return self._ai_result

    @property
    def applied_run(self) -> AIFeedbackRun | None:
        return self._applied_run

    def _build_ui(self) -> None:
        t = get_tokens(self._theme)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel("AI Sheet Learning & Feedback")
        title.setProperty("role", "pageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        cmd_label = (self._settings.ai_cli_command or "agy").strip()
        if len(cmd_label) > 38:
            cmd_label = cmd_label[:35] + "..."
        badge = QLabel(cmd_label)
        badge.setProperty("mono", True)
        badge.setStyleSheet(
            f"background-color: {t['accent_tint']}; color: {t['accent']}; "
            f"border: 1px solid {t['accent_border']}; border-radius: 5px; "
            "padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )
        hdr.addWidget(badge)
        outer.addLayout(hdr)

        sub = QLabel(
            "Analyzes synced Backlog Cases rows and reviewer feedback (Pass / Needs work / Fail) to propose "
            "new scenarios, template refinements, learned QA rules, and normalized operators/providers. "
            "Nothing is saved to SQLite until you review and approve."
        )
        sub.setProperty("role", "pageSubtitle")
        sub.setWordWrap(True)
        outer.addWidget(sub)

        # Deterministic Sheet Insights Strip
        self.insights_card = QFrame()
        self.insights_card.setProperty("panel", True)
        ic_l = QVBoxLayout(self.insights_card)
        ic_l.setContentsMargins(12, 9, 12, 9)
        ic_l.setSpacing(5)

        ic_top = QHBoxLayout()
        ic_top.setSpacing(8)
        ic_hdr = QLabel("SYNCED SHEET KNOWLEDGE SNAPSHOT")
        ic_hdr.setProperty("role", "sectionLabel")
        ic_top.addWidget(ic_hdr)
        ic_top.addStretch()
        self.quick_lookups_btn = QPushButton("Quick Add Unlisted Lookups (No AI)")
        self.quick_lookups_btn.setProperty("chip", True)
        self.quick_lookups_btn.setToolTip(
            "Add frequent unlisted operators/providers from the spreadsheet directly into SQLite without calling AI"
        )
        self.quick_lookups_btn.clicked.connect(self._quick_sync_lookups)
        ic_top.addWidget(self.quick_lookups_btn)
        ic_l.addLayout(ic_top)

        self.insights_stats_lbl = QLabel("")
        self.insights_stats_lbl.setProperty("mono", True)
        self.insights_stats_lbl.setWordWrap(True)
        self.insights_stats_lbl.setStyleSheet(f"color: {t['ink']}; font-size: 11.5px;")
        ic_l.addWidget(self.insights_stats_lbl)

        self.insights_detail_lbl = QLabel("")
        self.insights_detail_lbl.setProperty("role", "hint")
        self.insights_detail_lbl.setWordWrap(True)
        ic_l.addWidget(self.insights_detail_lbl)
        outer.addWidget(self.insights_card)

        # Scope Selector + Analyze Button
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(6)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_btns: dict[str, QPushButton] = {}
        mode_specs = [
            ("delta", f"New / Updated ({self._insights.unanalyzed_rows})"),
            ("recent", "Recent 60 Rows"),
            ("reviewer", "Reviewer Feedback Focus"),
        ]
        for key, label in mode_specs:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("chip", True)
            if key == self._mode:
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, k=key: self._set_mode(k))
            self._mode_group.addButton(btn)
            self._mode_btns[key] = btn
            ctrl_row.addWidget(btn)

        ctrl_row.addStretch()

        self.analyze_btn = QPushButton("Analyze Sheet with AI")
        self.analyze_btn.setProperty("variant", "primary")
        self.analyze_btn.setIcon(make_icon("spark", t["accent_ink"], 14))
        self.analyze_btn.setMinimumHeight(34)
        self.analyze_btn.clicked.connect(self.start_analysis)
        ctrl_row.addWidget(self.analyze_btn)
        outer.addLayout(ctrl_row)

        # Status Line
        self.status_lbl = QLabel("")
        self.status_lbl.setProperty("mono", True)
        self.status_lbl.setWordWrap(True)
        self.status_lbl.hide()
        outer.addWidget(self.status_lbl)

        # Scrollable Review Container
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_body = QWidget()
        self.results_layout = QVBoxLayout(self.results_body)
        self.results_layout.setContentsMargins(0, 2, 10, 4)
        self.results_layout.setSpacing(10)

        self.empty_placeholder = QLabel(
            "Click 'Analyze Sheet with AI' to inspect your Backlog Cases rows and generate reviewable "
            "suggestions for new scenarios, template improvements, QA rules, and operators/providers."
        )
        self.empty_placeholder.setProperty("role", "hint")
        self.empty_placeholder.setWordWrap(True)
        self.empty_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_placeholder.setContentsMargins(24, 36, 24, 36)
        self.results_layout.addWidget(self.empty_placeholder)
        self.results_layout.addStretch()

        self.scroll.setWidget(self.results_body)
        outer.addWidget(self.scroll, 1)

        # Footer
        foot = QHBoxLayout()
        foot.setSpacing(8)

        self.mark_analyzed_chk = QCheckBox("Mark analyzed rows as learned (skip on next delta run)")
        self.mark_analyzed_chk.setChecked(True)
        foot.addWidget(self.mark_analyzed_chk)
        foot.addStretch()

        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)

        self.apply_btn = QPushButton("Apply Selected to Database")
        self.apply_btn.setProperty("variant", "primary")
        self.apply_btn.setIcon(make_icon("check_plain", t["accent_ink"], 14))
        self.apply_btn.setMinimumHeight(34)
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_selected)

        foot.addWidget(self.cancel_btn)
        foot.addWidget(self.apply_btn)
        outer.addLayout(foot)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=125, start_opacity=0.72)

    def _set_mode(self, mode: str) -> None:
        self._mode = mode

    def _refresh_insights_banner(self) -> None:
        self._insights = compute_sheet_insights(self._db)
        ins = self._insights
        rev_pass = ins.reviewer_counts.get("Pass", 0)
        rev_work = ins.reviewer_counts.get("Needs work", 0)
        rev_fail = ins.reviewer_counts.get("Fail", 0)
        active_rules = len(self._db.list_learned_rules(active_only=True))

        self.insights_stats_lbl.setText(
            f"Indexed: {ins.total_rows} rows ({ins.live_rows} Live)  |  "
            f"New/Unanalyzed: {ins.unanalyzed_rows}  |  "
            f"Reviewer: {rev_pass} Pass · {rev_work} Needs work · {rev_fail} Fail  |  "
            f"Active Rules: {active_rules}"
        )

        detail_parts: list[str] = []
        if ins.top_failed_checks:
            top_fc = ", ".join(f"{n} ({c}x)" for n, c in ins.top_failed_checks[:3])
            detail_parts.append(f"Top failed checks: {top_fc}")
        if ins.unlisted_operators:
            detail_parts.append(f"{len(ins.unlisted_operators)} unlisted operator(s)")
        if ins.unlisted_providers:
            detail_parts.append(f"{len(ins.unlisted_providers)} unlisted provider(s)")
        if not detail_parts:
            detail_parts.append(
                "Drop a Backlog Cases .xlsx/.csv in sheet_sync/ or use Sync Clipboard to populate sheet memory."
                if ins.total_rows == 0
                else "All detected operators/providers are already synced in your local database."
            )
        self.insights_detail_lbl.setText("  •  ".join(detail_parts))

        if "delta" in self._mode_btns:
            self._mode_btns["delta"].setText(f"New / Updated ({ins.unanalyzed_rows})")
        freq_ops = [n for n, cnt in ins.unlisted_operators if cnt >= 2]
        freq_provs = [n for n, cnt in ins.unlisted_providers if cnt >= 2]
        self.quick_lookups_btn.setEnabled(bool(freq_ops or freq_provs))
        self.analyze_btn.setEnabled(ins.total_rows > 0)

    def _quick_sync_lookups(self) -> None:
        ins = compute_sheet_insights(self._db)
        added = 0
        for name, cnt in ins.unlisted_operators:
            if cnt >= 2:
                self._db.add_lookup_item("operator", name)
                added += 1
        for name, cnt in ins.unlisted_providers:
            if cnt >= 2:
                self._db.add_lookup_item("provider", name)
                added += 1
        self._refresh_insights_banner()
        if added:
            flash_button_confirm(
                self.quick_lookups_btn, f"Added {added}", kind="ok", duration_ms=1200, theme=self._theme
            )
            self._set_status(
                f"Added {added} recurring operator/provider name(s) (>=2 occurrences) permanently to SQLite.",
                "ok",
            )
        else:
            self._set_status("No recurring unlisted operators/providers (>=2x) to add.", "info")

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
        self.analyze_btn.setText(f"Analyzing{dots}")

    def start_analysis(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        rows = select_rows_for_learning(self._db, mode=self._mode, max_cases=60)
        if not rows:
            shake_widget(self.analyze_btn, amplitude=4.0, duration_ms=230)
            self._set_status(
                "No spreadsheet rows indexed yet. Load a Backlog Cases .xlsx/.csv in sheet_sync/ first.",
                "warn",
            )
            return

        provider = self._provider_override or create_ai_provider(self._settings, timeout_seconds=120)
        if not provider.is_available():
            shake_widget(self.analyze_btn, amplitude=4.0, duration_ms=230)
            self._set_status(
                "AI CLI not found on PATH. Configure it in Scenarios & Settings -> AI Connector.",
                "error",
            )
            return

        self._analyzed_rows = rows
        self._ai_result = None
        ins = compute_sheet_insights(self._db)

        req = build_sheet_learning_request(
            rows,
            scenarios=self._db.list_scenarios(),
            existing_rules=self._db.list_learned_rules(),
            operators=self._db.list_lookup_items("operator"),
            providers=self._db.list_lookup_items("provider"),
            top_failed_checks=ins.top_failed_checks,
            top_followup_alerts=ins.top_followup_alerts,
            unlisted_operators=ins.unlisted_operators,
            unlisted_providers=ins.unlisted_providers,
            analysis_mode=self._mode,
        )

        self.apply_btn.setEnabled(False)
        self.analyze_btn.setEnabled(False)
        self._dot_phase = 1
        self.analyze_btn.setText("Analyzing.")
        self._dot_timer.start()
        self._set_status(
            f"Sending {len(rows)} Backlog Cases row(s) + reviewer patterns to AI CLI ({self._mode} mode)...",
            "info",
        )

        self._worker = AIWorker(provider, req, self)
        self._worker.completed.connect(self._on_analysis_done)
        self._worker.start()

    def _on_analysis_done(self, response: AIResponse) -> None:
        if not shiboken6.isValid(self):
            return
        self._dot_timer.stop()
        self.analyze_btn.setEnabled(True)
        self.analyze_btn.setText("Re-analyze with AI")

        if not response.ok or not isinstance(response.structured_output, dict):
            err = response.error or "AI CLI did not return valid learning JSON."
            self._set_status(f"AI Learning failed: {err}", "error")
            shake_widget(self.status_lbl, amplitude=4.0, duration_ms=240)
            return

        self._ai_result = response.structured_output
        self._render_suggestions(self._ai_result, response.duration_seconds)
        dur = f" in {response.duration_seconds:.1f}s" if response.duration_seconds is not None else ""
        self._set_status(
            f"Analysis completed{dur} across {len(self._analyzed_rows)} row(s). Review and approve items below.",
            "ok",
        )

    def _clear_results_layout(self) -> None:
        self._new_sc_checks.clear()
        self._imp_sc_checks.clear()
        self._rule_checks.clear()
        self._op_checks.clear()
        self._prov_checks.clear()
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _render_suggestions(self, data: dict[str, Any], duration: float | None) -> None:
        self._clear_results_layout()
        t = get_tokens(self._theme)

        # 1. Executive Summary
        summary = str(data.get("executive_summary", "") or "").strip()
        if summary:
            sum_card = QFrame()
            sum_card.setProperty("panel", True)
            sl = QVBoxLayout(sum_card)
            sl.setContentsMargins(12, 10, 12, 10)
            sl.setSpacing(4)
            s_hdr = QLabel("AI EXECUTIVE SUMMARY")
            s_hdr.setProperty("role", "sectionLabel")
            s_body = QLabel(summary)
            s_body.setWordWrap(True)
            s_body.setStyleSheet(f"color: {t['ink']}; font-size: 12.5px;")
            sl.addWidget(s_hdr)
            sl.addWidget(s_body)
            self.results_layout.addWidget(sum_card)

        # 2. New Scenarios
        new_scenarios = data.get("new_scenarios") or []
        if new_scenarios:
            sec_lbl = QLabel(f"NEW RECURRING SCENARIOS PROPOSED ({len(new_scenarios)})")
            sec_lbl.setProperty("role", "sectionLabel")
            self.results_layout.addWidget(sec_lbl)

            for item in new_scenarios:
                if not isinstance(item, dict):
                    continue
                warnings = validate_suggested_scenario(item)
                card = QFrame()
                card.setProperty("panel", True)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(12, 9, 12, 9)
                cl.setSpacing(5)

                top = QHBoxLayout()
                title = str(item.get("title", "Untitled Scenario"))
                cat = str(item.get("category", "General"))
                code = str(item.get("code", ""))
                ev_cnt = item.get("evidence_count", 0)
                cb = QCheckBox(f"{title}  [{cat} · {code}]")
                cb.setChecked(len(warnings) == 0)
                cb.setStyleSheet("font-weight: 600;")
                cb.toggled.connect(self._update_apply_button_state)
                self._new_sc_checks.append((cb, item))
                top.addWidget(cb, 1)

                qa_pill = QLabel("QA Safe" if not warnings else f"{len(warnings)} QA Warning(s)")
                qa_pill.setProperty("mono", True)
                if not warnings:
                    qa_pill.setStyleSheet(
                        f"background-color: {t['accent_tint']}; color: {t['accent']}; "
                        f"border: 1px solid {t['accent_border']}; border-radius: 4px; padding: 1px 6px; font-size: 10.5px;"
                    )
                else:
                    qa_pill.setStyleSheet(
                        f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                        f"border: 1px solid {t['amber_border']}; border-radius: 4px; padding: 1px 6px; font-size: 10.5px;"
                    )
                top.addWidget(qa_pill)
                cl.addLayout(top)

                rationale = str(item.get("rationale", "") or "").strip()
                if rationale:
                    rlbl = QLabel(f"Why ({ev_cnt}x): {rationale}")
                    rlbl.setWordWrap(True)
                    rlbl.setProperty("role", "hint")
                    cl.addWidget(rlbl)

                meta_lbl = QLabel(
                    f"State: {item.get('default_case_state', '')}  |  "
                    f"Actions: {item.get('default_actions_taken', '')}  |  "
                    f"Summary: {item.get('default_issue_summary', '')}"
                )
                meta_lbl.setProperty("mono", True)
                meta_lbl.setWordWrap(True)
                meta_lbl.setStyleSheet(f"color: {t['muted']}; font-size: 11px;")
                cl.addWidget(meta_lbl)

                tpl = str(item.get("response_template", "") or "").strip()
                if tpl:
                    snip = tpl if len(tpl) <= 320 else tpl[:317].rstrip() + "..."
                    tlbl = QLabel(snip)
                    tlbl.setProperty("mono", True)
                    tlbl.setWordWrap(True)
                    tlbl.setStyleSheet(
                        f"background-color: {t['control']}; border: 1px solid {t['border']}; "
                        f"border-radius: 5px; padding: 6px 8px; color: {t['ink']}; font-size: 11px;"
                    )
                    cl.addWidget(tlbl)

                if warnings:
                    wlbl = QLabel("Guardrail note: " + " | ".join(warnings))
                    wlbl.setWordWrap(True)
                    wlbl.setStyleSheet(f"color: {t['amber']}; font-size: 11px;")
                    cl.addWidget(wlbl)

                self.results_layout.addWidget(card)

        # 3. Existing Scenario Improvements
        improvements = data.get("scenario_improvements") or []
        valid_imps = [
            imp
            for imp in improvements
            if isinstance(imp, dict)
            and self._db.get_scenario_by_code(str(imp.get("target_code", "") or "").strip()) is not None
            and any(
                str(imp.get(k, "") or "").strip()
                for k in (
                    "suggested_runbook_tip",
                    "suggested_reasoning_improvement",
                    "suggested_template_improvement",
                )
            )
        ]
        if valid_imps:
            sec_lbl = QLabel(f"EXISTING SCENARIO REFINEMENTS ({len(valid_imps)})")
            sec_lbl.setProperty("role", "sectionLabel")
            self.results_layout.addWidget(sec_lbl)

            for imp in valid_imps:
                card = QFrame()
                card.setProperty("panel", True)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(12, 9, 12, 9)
                cl.setSpacing(4)

                code = str(imp.get("target_code", ""))
                ttitle = str(imp.get("target_title", code))
                cb = QCheckBox(f"Update {code} — {ttitle}")
                cb.setChecked(True)
                cb.setStyleSheet("font-weight: 600;")
                cb.toggled.connect(self._update_apply_button_state)
                self._imp_sc_checks.append((cb, imp))
                cl.addWidget(cb)

                rat = str(imp.get("rationale", "") or "").strip()
                if rat:
                    rl = QLabel(rat)
                    rl.setWordWrap(True)
                    rl.setProperty("role", "hint")
                    cl.addWidget(rl)

                for key, label in [
                    ("suggested_runbook_tip", "New Runbook Tip"),
                    ("suggested_reasoning_improvement", "Updated Reasoning"),
                    ("suggested_template_improvement", "Updated Template"),
                ]:
                    val = str(imp.get(key, "") or "").strip()
                    if val:
                        snip = val if len(val) <= 260 else val[:257].rstrip() + "..."
                        bl = QLabel(f"{label}: {snip}")
                        bl.setProperty("mono", True)
                        bl.setWordWrap(True)
                        bl.setStyleSheet(f"color: {t['muted']}; font-size: 11px;")
                        cl.addWidget(bl)

                self.results_layout.addWidget(card)

        # 4. Learned QA Rules (injected into AI Auto-Fill & AI Polish!)
        rules = data.get("learned_rules") or []
        if rules:
            sec_lbl = QLabel(
                f"LEARNED QA RULES FOR AI AUTO-FILL & POLISH ({len(rules)})"
            )
            sec_lbl.setProperty("role", "sectionLabel")
            self.results_layout.addWidget(sec_lbl)

            for rule in rules:
                if not isinstance(rule, dict):
                    continue
                card = QFrame()
                card.setProperty("panel", True)
                cl = QVBoxLayout(card)
                cl.setContentsMargins(12, 8, 12, 8)
                cl.setSpacing(3)

                rtitle = str(rule.get("title", "QA Lesson"))
                rcat = str(rule.get("category", "QA"))
                cb = QCheckBox(f"[{rcat}] {rtitle}")
                cb.setChecked(True)
                cb.setStyleSheet("font-weight: 600;")
                cb.toggled.connect(self._update_apply_button_state)
                self._rule_checks.append((cb, rule))
                cl.addWidget(cb)

                rtxt = QLabel(str(rule.get("rule_text", "") or "").strip())
                rtxt.setWordWrap(True)
                rtxt.setStyleSheet(f"color: {t['ink']}; font-size: 12px;")
                cl.addWidget(rtxt)

                src = str(rule.get("source_summary", "") or "").strip()
                if src:
                    slbl = QLabel(f"Evidence: {src}")
                    slbl.setWordWrap(True)
                    slbl.setProperty("role", "hint")
                    cl.addWidget(slbl)

                self.results_layout.addWidget(card)

        # 5. Normalized Operators & Providers
        existing_ops = {o.lower() for o in self._db.list_lookup_items("operator")}
        existing_provs = {p.lower() for p in self._db.list_lookup_items("provider")}
        sug_ops = [
            str(o).strip()
            for o in (data.get("suggested_operators") or [])
            if str(o).strip() and str(o).strip().lower() not in existing_ops
        ]
        sug_provs = [
            str(p).strip()
            for p in (data.get("suggested_providers") or [])
            if str(p).strip() and str(p).strip().lower() not in existing_provs
        ]
        if sug_ops or sug_provs:
            sec_lbl = QLabel(
                f"NORMALIZED OPERATORS & PROVIDERS ({len(sug_ops) + len(sug_provs)})"
            )
            sec_lbl.setProperty("role", "sectionLabel")
            self.results_layout.addWidget(sec_lbl)

            lk_card = QFrame()
            lk_card.setProperty("panel", True)
            lk_grid = QGridLayout(lk_card)
            lk_grid.setContentsMargins(12, 9, 12, 9)
            lk_grid.setHorizontalSpacing(14)
            lk_grid.setVerticalSpacing(4)

            idx = 0
            for op in sug_ops:
                cb = QCheckBox(f"Operator: {op}")
                cb.setChecked(True)
                cb.toggled.connect(self._update_apply_button_state)
                self._op_checks.append((cb, op))
                lk_grid.addWidget(cb, idx // 3, idx % 3)
                idx += 1
            for pr in sug_provs:
                cb = QCheckBox(f"Provider: {pr}")
                cb.setChecked(True)
                cb.toggled.connect(self._update_apply_button_state)
                self._prov_checks.append((cb, pr))
                lk_grid.addWidget(cb, idx // 3, idx % 3)
                idx += 1
            self.results_layout.addWidget(lk_card)

        if not (
            self._new_sc_checks
            or self._imp_sc_checks
            or self._rule_checks
            or self._op_checks
            or self._prov_checks
        ):
            none_lbl = QLabel(
                "Your scenario library and QA rules already cover this batch cleanly — no new changes needed!"
            )
            none_lbl.setProperty("role", "hint")
            none_lbl.setWordWrap(True)
            self.results_layout.addWidget(none_lbl)

        self.results_layout.addStretch()
        self._update_apply_button_state()
        pulse_widget(self.scroll, "ok", self._theme, duration_ms=420, radius=8.0)

    def _selected_count(self) -> int:
        return (
            sum(1 for cb, _ in self._new_sc_checks if cb.isChecked())
            + sum(1 for cb, _ in self._imp_sc_checks if cb.isChecked())
            + sum(1 for cb, _ in self._rule_checks if cb.isChecked())
            + sum(1 for cb, _ in self._op_checks if cb.isChecked())
            + sum(1 for cb, _ in self._prov_checks if cb.isChecked())
        )

    def _update_apply_button_state(self) -> None:
        cnt = self._selected_count()
        can_apply = self._ai_result is not None and (cnt > 0 or self.mark_analyzed_chk.isChecked())
        self.apply_btn.setEnabled(can_apply)
        if cnt > 0:
            self.apply_btn.setText(f"Apply {cnt} Selected to Database")
        elif self._ai_result is not None:
            self.apply_btn.setText("Mark Batch as Learned")
        else:
            self.apply_btn.setText("Apply Selected to Database")

    def apply_selected(self) -> None:
        if self._ai_result is None:
            return
        sel_new_sc = [item for cb, item in self._new_sc_checks if cb.isChecked()]
        sel_imp_sc = [item for cb, item in self._imp_sc_checks if cb.isChecked()]
        sel_rules = [item for cb, item in self._rule_checks if cb.isChecked()]
        sel_ops = [op for cb, op in self._op_checks if cb.isChecked()]
        sel_provs = [pr for cb, pr in self._prov_checks if cb.isChecked()]

        self._applied_run = apply_learning_selections(
            self._db,
            source_label=self._source_label,
            rows_analyzed=len(self._analyzed_rows),
            analyzed_fingerprints=[r.fingerprint for r in self._analyzed_rows],
            mark_analyzed=self.mark_analyzed_chk.isChecked(),
            summary=str(self._ai_result.get("executive_summary", "") or ""),
            new_scenarios=sel_new_sc,
            scenario_improvements=sel_imp_sc,
            learned_rules=sel_rules,
            operators=sel_ops,
            providers=sel_provs,
        )
        self.accept()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._dot_timer.stop()
        if self._worker is not None and self._worker.isRunning():
            try:
                self._worker.completed.disconnect(self._on_analysis_done)
            except RuntimeError:
                pass
            self._worker.wait(500)
        super().closeEvent(event)
