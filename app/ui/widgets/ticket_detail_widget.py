"""Rich responsive Ticket Details inspector panel & expandable dialog for Shift Queue rows."""

from __future__ import annotations

import html as html_lib

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.db.models import CaseRecord, SheetCaseRow
from app.services.clipboard_excel import copy_plain_text
from app.services.sheet_sync import extract_urls_from_text
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget
from app.ui.theme import get_tokens
from app.ui.widgets.flow_layout import FlowLayout, SplitFlowLayout, make_flow_group


def _insert_soft_breaks(url: str, chunk: int = 28) -> str:
    """Insert zero-width break opportunities into long URLs so Qt wraps them cleanly inside narrow cards."""
    escaped = html_lib.escape(url)
    # Break naturally after slashes, query chars, or dashes; fallback every `chunk` chars
    for sep in ("/", "?", "&amp;", "=", "-", "_"):
        escaped = escaped.replace(sep, f"{sep}&#8203;")
    return escaped


class TicketDetailPanel(QWidget):
    """Responsive scrollable full-details inspector for a local CaseRecord or read-only SheetCaseRow."""

    loadToQuickCaseRequested = Signal()
    copyExcelMainRequested = Signal()
    copyExcelFollowupRequested = Signal()
    expandRequested = Signal()
    toastRequested = Signal(str, str)

    def __init__(
        self,
        *,
        theme: str = "dark",
        show_expand_btn: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._show_expand_btn = show_expand_btn
        self._case: CaseRecord | None = None
        self._sheet_row: SheetCaseRow | None = None
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._build_ui()
        self.clear()

    @property
    def current_case(self) -> CaseRecord | None:
        return self._case

    @property
    def current_sheet_row(self) -> SheetCaseRow | None:
        return self._sheet_row

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        # Empty state label
        self.empty_lbl = QLabel(
            "Click any ticket in My Local Queue or Live Sheet View to inspect its complete details here.\n\n"
            "Tip: Double-click a row or click 'Expand' to open the ticket in a larger window."
        )
        self.empty_lbl.setProperty("role", "hint")
        self.empty_lbl.setWordWrap(True)
        self.empty_lbl.setMinimumWidth(0)
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setContentsMargins(16, 40, 16, 40)
        outer.addWidget(self.empty_lbl)

        # Main populated container
        self.content_wrap = QWidget()
        self.content_wrap.setProperty("transparent", True)
        self.content_wrap.setMinimumWidth(0)
        cw_l = QVBoxLayout(self.content_wrap)
        cw_l.setContentsMargins(0, 0, 0, 0)
        cw_l.setSpacing(8)

        # Top header card (title left + pills right, wrapping cleanly when narrow)
        hdr_card = QFrame()
        hdr_card.setProperty("panel", True)
        hdr_card.setMinimumWidth(0)
        hl = QVBoxLayout(hdr_card)
        hl.setContentsMargins(10, 9, 10, 9)
        hl.setSpacing(7)

        title_row = SplitFlowLayout(margin=0, h_spacing=8, v_spacing=5)
        self.ticket_title_lbl = QLabel("")
        self.ticket_title_lbl.setProperty("mono", True)
        self.ticket_title_lbl.setWordWrap(True)
        self.ticket_title_lbl.setMinimumWidth(0)
        self.ticket_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.ticket_title_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ticket_title_lbl.setStyleSheet("font-size: 13.5px; font-weight: 700; background: transparent;")

        self.state_pill = QLabel("")
        self.type_pill = QLabel("")
        self.source_pill = QLabel("")
        for pill in (self.state_pill, self.type_pill, self.source_pill):
            pill.setProperty("mono", True)
        pills_group = make_flow_group(
            self.state_pill, self.type_pill, self.source_pill, h_spacing=5, v_spacing=4
        )
        title_row.addWidget(self.ticket_title_lbl)
        title_row.addWidget(pills_group)
        hl.addLayout(title_row)

        # Action bar — primary actions left, Expand flush right when on 1 row (wraps cleanly when narrow)
        act_flow = FlowLayout(margin=0, h_spacing=5, v_spacing=5, push_last_right=True)
        self.btn_load_case = QPushButton(" Load")
        self.btn_load_case.setProperty("variant", "primary")
        self.btn_load_case.setFixedHeight(27)
        self.btn_load_case.setStyleSheet("padding: 2px 9px; font-size: 11.5px;")
        self.btn_load_case.setToolTip("Load or edit this ticket in Quick Case")
        self.btn_load_case.clicked.connect(self.loadToQuickCaseRequested.emit)

        self.btn_copy_reply = QPushButton(" Reply")
        self.btn_copy_reply.setProperty("chip", True)
        self.btn_copy_reply.setFixedHeight(27)
        self.btn_copy_reply.setStyleSheet("padding: 2px 8px; font-size: 11.5px;")
        self.btn_copy_reply.setToolTip("Copy Conclusion reply (Column L) for Teams")
        self.btn_copy_reply.clicked.connect(self._copy_reply)

        self.btn_copy_ap = QPushButton("A-P")
        self.btn_copy_ap.setProperty("chip", True)
        self.btn_copy_ap.setFixedHeight(27)
        self.btn_copy_ap.setStyleSheet("padding: 2px 8px; font-size: 11.5px;")
        self.btn_copy_ap.setToolTip("Copy Excel row A-P")
        self.btn_copy_ap.clicked.connect(self.copyExcelMainRequested.emit)

        self.btn_copy_fu = QPushButton("AS-AZ")
        self.btn_copy_fu.setProperty("variant", "amber")
        self.btn_copy_fu.setFixedHeight(27)
        self.btn_copy_fu.setStyleSheet("padding: 2px 8px; font-size: 11.5px;")
        self.btn_copy_fu.setToolTip("Copy Open-Case Follow-up columns AS-AZ")
        self.btn_copy_fu.clicked.connect(self.copyExcelFollowupRequested.emit)

        self.btn_expand = QPushButton("Expand")
        self.btn_expand.setProperty("chip", True)
        self.btn_expand.setFixedHeight(27)
        self.btn_expand.setStyleSheet("padding: 2px 8px; font-size: 11.5px;")
        self.btn_expand.setToolTip("Open full-size ticket details window")
        self.btn_expand.clicked.connect(self.expandRequested.emit)
        self.btn_expand.setVisible(self._show_expand_btn)

        for b in (
            self.btn_load_case,
            self.btn_copy_reply,
            self.btn_copy_ap,
            self.btn_copy_fu,
            self.btn_expand,
        ):
            act_flow.addWidget(b)
        hl.addLayout(act_flow)
        cw_l.addWidget(hdr_card)

        # Scrollable sections body (strictly shrinks to viewport width, zero horizontal clipping)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumWidth(0)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_widget = QWidget()
        self.body_widget.setMinimumWidth(0)
        self.body_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(0, 0, 6, 4)
        self.body_layout.setSpacing(8)
        self.scroll.setWidget(self.body_widget)
        cw_l.addWidget(self.scroll, 1)

        outer.addWidget(self.content_wrap, 1)
        self._apply_icons()

    def _apply_icons(self) -> None:
        t = get_tokens(self._theme)
        self.btn_load_case.setIcon(make_icon("arrow_right", t["accent_ink"], 13))
        self.btn_copy_reply.setIcon(make_icon("copy", t["muted"], 12))

    def apply_theme(self, mode: str) -> None:
        self._theme = mode
        self._apply_icons()
        if self._sheet_row is not None:
            self.set_sheet_row(self._sheet_row)
        elif self._case is not None:
            self.set_local_case(self._case)

    def clear(self) -> None:
        self._case = None
        self._sheet_row = None
        self.content_wrap.hide()
        self.empty_lbl.show()

    def set_local_case(self, case: CaseRecord) -> None:
        self._case = case
        self._sheet_row = None
        self.btn_load_case.setText(" Edit")
        self._render(case, sheet_row=None)

    def set_sheet_row(self, sheet_row: SheetCaseRow) -> None:
        self._case = sheet_row.case
        self._sheet_row = sheet_row
        self.btn_load_case.setText(" Load")
        self._render(sheet_row.case, sheet_row=sheet_row)

    def _clear_body(self) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _add_kv_section(self, title: str, pairs: list[tuple[str, str]]) -> None:
        non_empty = [(k, v.strip()) for k, v in pairs if (v or "").strip()]
        if not non_empty:
            return
        t = get_tokens(self._theme)
        card = QFrame()
        card.setProperty("panel", True)
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 8, 10, 9)
        cl.setSpacing(6)

        hdr = QLabel(title)
        hdr.setProperty("role", "sectionLabel")
        hdr.setWordWrap(True)
        hdr.setMinimumWidth(0)
        cl.addWidget(hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        for row_idx, (k, v) in enumerate(non_empty):
            kl = QLabel(k)
            kl.setProperty("role", "fieldLabel")
            kl.setMinimumWidth(0)
            kl.setMaximumWidth(120)
            kl.setWordWrap(True)
            kl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

            vl = QLabel(v)
            vl.setProperty("mono", True)
            vl.setWordWrap(True)
            vl.setMinimumWidth(0)
            vl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vl.setStyleSheet(f"color: {t['ink']}; font-size: 11.5px; background: transparent;")
            grid.addWidget(kl, row_idx, 0)
            grid.addWidget(vl, row_idx, 1)
        cl.addLayout(grid)
        self.body_layout.addWidget(card)

    def _add_text_block(self, title: str, text: str, *, monospace: bool = False) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        t = get_tokens(self._theme)
        card = QFrame()
        card.setProperty("panel", True)
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 8, 10, 9)
        cl.setSpacing(5)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        hdr = QLabel(title)
        hdr.setProperty("role", "sectionLabel")
        hdr.setMinimumWidth(0)
        hdr.setWordWrap(True)
        hdr_row.addWidget(hdr, 1)

        copy_b = QPushButton("Copy")
        copy_b.setProperty("chip", True)
        copy_b.setFixedHeight(22)
        copy_b.setStyleSheet("padding: 1px 8px; font-size: 10.5px;")
        copy_b.clicked.connect(
            lambda checked, txt=cleaned, lbl=title, b=copy_b: self._copy_text_block(txt, lbl, b)
        )
        hdr_row.addWidget(copy_b, 0, Qt.AlignmentFlag.AlignTop)
        cl.addLayout(hdr_row)

        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setMinimumWidth(0)
        box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        box.setPlainText(cleaned)
        if monospace:
            box.setProperty("mono", True)
        line_est = max(2, min(14, cleaned.count("\n") + (len(cleaned) // 46) + 2))
        box.setFixedHeight(max(52, min(240, line_est * 19 + 14)))
        box.setStyleSheet(
            f"background-color: {t['control']}; border: 1px solid {t['border']}; "
            f"border-radius: 5px; padding: 6px; color: {t['ink']}; font-size: 12px;"
        )
        cl.addWidget(box)
        self.body_layout.addWidget(card)

    @staticmethod
    def _collect_links(case: CaseRecord, sheet_row: SheetCaseRow | None) -> list[tuple[str, str]]:
        """Combine native spreadsheet hyperlinks and inline HTTP(S) URLs without duplicates."""
        links: list[tuple[str, str]] = []
        seen: set[str] = set()
        if sheet_row is not None:
            for lbl, url in sheet_row.links:
                cleaned = (url or "").strip()
                if cleaned.lower().startswith(("http://", "https://")) and cleaned not in seen:
                    seen.add(cleaned)
                    links.append((lbl or "Sheet Link", cleaned))

        text_fields = [
            ("Ticket ID", case.ticket_id),
            ("Issue Summary", case.issue_summary),
            ("Reasoning", case.reasoning),
            ("Conclusion", case.conclusion),
            ("Situation", case.current_situation),
            ("Next Action", case.next_action),
            ("Known Outcome", case.known_outcome),
        ]
        if sheet_row is not None:
            text_fields.append(("Reviewer Notes", sheet_row.reviewer_notes))

        for lbl, raw in text_fields:
            if raw and "http" in raw.lower():
                for u in extract_urls_from_text(raw):
                    if u not in seen:
                        seen.add(u)
                        links.append((lbl, u))
        return links

    def _add_links_section(self, links: list[tuple[str, str]]) -> None:
        if not links:
            return
        t = get_tokens(self._theme)
        card = QFrame()
        card.setProperty("panel", True)
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 8, 10, 9)
        cl.setSpacing(7)

        hdr = QLabel(f"LINKED URLS ({len(links)})")
        hdr.setProperty("role", "sectionLabel")
        cl.addWidget(hdr)

        for label, url in links:
            item_box = QFrame()
            item_box.setMinimumWidth(0)
            item_box.setStyleSheet(
                f"QFrame {{ background-color: {t['control']}; border: 1px solid {t['border']}; "
                "border-radius: 5px; }"
            )
            il = QVBoxLayout(item_box)
            il.setContentsMargins(8, 6, 8, 6)
            il.setSpacing(4)

            # Row 1: Field tag + Open & Copy buttons (always visible, never pushed off-screen!)
            top = QHBoxLayout()
            top.setSpacing(6)
            tag = QLabel(label)
            tag.setProperty("role", "fieldLabel")
            tag.setMinimumWidth(0)
            tag.setStyleSheet(f"color: {t['muted']}; font-size: 10.5px; font-weight: 600; border: none; background: transparent;")
            top.addWidget(tag, 1)

            open_b = QPushButton("Open")
            open_b.setProperty("chip", True)
            open_b.setFixedHeight(22)
            open_b.setStyleSheet("padding: 1px 8px; font-size: 10.5px;")
            open_b.setToolTip(f"Open in browser: {url}")
            open_b.clicked.connect(lambda checked, u=url: self._open_url(u))
            top.addWidget(open_b)

            copy_b = QPushButton("Copy")
            copy_b.setProperty("chip", True)
            copy_b.setFixedHeight(22)
            copy_b.setStyleSheet("padding: 1px 8px; font-size: 10.5px;")
            copy_b.clicked.connect(
                lambda checked, u=url, b=copy_b: self._copy_text_block(u, "Link", b)
            )
            top.addWidget(copy_b)
            il.addLayout(top)

            # Row 2: Full clickable URL that wraps cleanly at any width
            safe_href = html_lib.escape(url, quote=True)
            wrapped_disp = _insert_soft_breaks(url)
            link_lbl = QLabel(
                f'<a href="{safe_href}" style="color: {t["sky"]}; text-decoration: underline;">{wrapped_disp}</a>'
            )
            link_lbl.setProperty("mono", True)
            link_lbl.setWordWrap(True)
            link_lbl.setMinimumWidth(0)
            link_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            link_lbl.setToolTip(url)
            link_lbl.setOpenExternalLinks(False)
            link_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            link_lbl.linkActivated.connect(self._open_url)
            link_lbl.setStyleSheet("font-size: 11px; border: none; background: transparent;")
            il.addWidget(link_lbl)

            cl.addWidget(item_box)

        self.body_layout.addWidget(card)

    def _open_url(self, url: str) -> None:
        cleaned = (url or "").strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            return
        QDesktopServices.openUrl(QUrl(cleaned))
        self.toastRequested.emit("Opened ticket link in browser.", "ok")

    def _render(self, case: CaseRecord, sheet_row: SheetCaseRow | None) -> None:
        t = get_tokens(self._theme)
        self.empty_lbl.hide()
        self.content_wrap.show()

        # Header title & pills
        tid = case.ticket_id.strip() or (f"Case #{case.id}" if case.id is not None else "Untitled Ticket")
        self.ticket_title_lbl.setText(tid)

        st = case.case_state or "Open"
        if st == "Closed":
            s_fg, s_bg, s_bd = t["accent"], t["accent_tint"], t["accent_border"]
        elif st in ("Pending", "In Progress"):
            s_fg, s_bg, s_bd = t["amber"], t["amber_bg"], t["amber_border"]
        else:
            s_fg, s_bg, s_bd = t["sky"], t["sky_bg"], t["sky_border"]
        self.state_pill.setText(st)
        self.state_pill.setStyleSheet(
            f"background-color: {s_bg}; color: {s_fg}; border: 1px solid {s_bd}; "
            "border-radius: 4px; padding: 2px 6px; font-size: 10.5px; font-weight: 600;"
        )

        self.type_pill.setText(case.case_type or "Live")
        self.type_pill.setStyleSheet(
            f"background-color: {t['control']}; color: {t['muted']}; border: 1px solid {t['border']}; "
            "border-radius: 4px; padding: 2px 6px; font-size: 10.5px;"
        )

        src_txt = f"Row #{sheet_row.excel_row_number}" if sheet_row is not None else f"Local #{case.id}"
        self.source_pill.setText(src_txt)
        self.source_pill.setStyleSheet(
            f"background-color: {t['sky_bg']}; color: {t['sky']}; border: 1px solid {t['sky_border']}; "
            "border-radius: 4px; padding: 2px 6px; font-size: 10.5px; font-weight: 600;"
        )

        self.btn_copy_reply.setEnabled(bool(case.conclusion.strip()))
        self.btn_copy_fu.setVisible(case.is_open_live())

        self._clear_body()

        # 0. Linked URLs (native Excel hyperlinks + inline HTTP/HTTPS URLs)
        links = self._collect_links(case, sheet_row)
        if links:
            self._add_links_section(links)
        elif sheet_row is not None:
            hint_lbl = QLabel(
                "No links found in this row (.csv exports strip Excel hyperlinks — export as .xlsx into sheet_sync/ or use Sync Clipboard to include linked URLs)."
            )
            hint_lbl.setProperty("role", "hint")
            hint_lbl.setWordWrap(True)
            hint_lbl.setMinimumWidth(0)
            hint_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            hint_lbl.setContentsMargins(4, 0, 4, 2)
            self.body_layout.addWidget(hint_lbl)

        # 1. Core Summary & Metadata (Columns A-P)
        self._add_kv_section(
            "TICKET OVERVIEW (COLUMNS A-P)",
            [
                ("Operator", case.operator_name),
                ("Team Member", case.team_member),
                ("Shift / Date", f"{case.shift_date} ({case.shift})" if case.shift_date else case.shift),
                ("Case Date", case.case_date),
                ("Actions Taken", case.actions_taken),
                ("Escalated To", case.escalated_to),
                ("Recorded?", case.recorded),
                ("Situation (Col O)", "" if case.case_type == "Practice" else case.current_situation),
                ("Est. Resolution", case.estimated_resolution_time),
            ],
        )

        # 2. Issue Summary, Reasoning & Conclusion
        self._add_text_block("ISSUE SUMMARY (COLUMN I)", case.issue_summary)
        self._add_text_block("REASONING (COLUMN K)", case.reasoning)
        self._add_text_block("CONCLUSION / REPLY (COLUMN L)", case.conclusion)

        # 3. Technical / Optional Details (Columns Q-Z + IDs)
        self._add_kv_section(
            "TECHNICAL & OPTIONAL DETAILS (COLUMNS Q-Z)",
            [
                ("Provider", case.provider),
                ("Player ID", case.player_id),
                ("Round ID", case.round_id),
                ("Game", case.game_name),
                ("Where Issue Sits", case.where_issue_sits),
                ("Money Involved?", case.money_involved),
                ("Amount (EUR)", case.amount_eur),
                ("Operators Affected", case.operators_affected),
                ("Scope Checked?", case.scope_checked),
                ("Session/Round ID Inc.?", case.session_or_round_id_included),
                ("Time UTC Inc.?", case.time_in_utc_included),
                ("Error Text Inc.?", case.error_text_included),
                ("Known Outcome", case.known_outcome),
            ],
        )

        # 4. Open-Case Follow-up (Columns AS-AZ)
        if case.is_open_live() or any(
            (case.why_unresolved, case.next_action, case.next_update_due, case.last_updated)
        ):
            self._add_kv_section(
                "OPEN-CASE FOLLOW-UP (COLUMNS AS-AZ)",
                [
                    ("Priority", case.priority),
                    ("Escalate Now?", case.escalate_now),
                    ("Why Unresolved", case.why_unresolved),
                    ("Next Action", case.next_action),
                    ("Follow Up Customer?", case.follow_up_customer),
                    ("Next Update Due", case.next_update_due),
                    ("Owner of Next Step", case.owner_next_step),
                    ("Last Updated", case.last_updated),
                ],
            )

        # 5. Spreadsheet QA / Reviewer Feedback (Columns AA-AR & BB)
        if sheet_row is not None:
            self._add_kv_section(
                "REVIEWER & SHEET QA CHECKS (COLUMNS AA-BB)",
                [
                    ("Row Check (AA)", sheet_row.row_check),
                    ("Reviewer Result (AO)", sheet_row.reviewer_result),
                    ("First Failed Check (AP)", sheet_row.first_failed_check),
                    ("Reviewer Notes (AQ)", sheet_row.reviewer_notes),
                    ("Follow-up Check (BB)", sheet_row.followup_check),
                ],
            )

        self.body_layout.addStretch()
        self.scroll.verticalScrollBar().setValue(0)

    def _copy_reply(self) -> None:
        if self._case is None or not self._case.conclusion.strip():
            return
        copy_plain_text(self._case.conclusion.strip())
        flash_button_confirm(self.btn_copy_reply, " Copied!", kind="ok", duration_ms=1100, theme=self._theme)
        self.toastRequested.emit("Copied ticket reply (Column L) to clipboard!", "ok")

    def _copy_text_block(self, text: str, label: str, btn: QPushButton) -> None:
        copy_plain_text(text)
        flash_button_confirm(btn, "Copied", kind="ok", duration_ms=950, theme=self._theme)
        self.toastRequested.emit(f"Copied {label.title()} to clipboard!", "ok")


class TicketDetailDialog(QDialog):
    """Full-size responsive modal window showing complete details of a Shift Queue / Live Sheet ticket."""

    def __init__(
        self,
        *,
        case: CaseRecord | None = None,
        sheet_row: SheetCaseRow | None = None,
        theme: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self.requested_action: str = ""  # "" | "load" | "copy_ap" | "copy_fu"

        target = sheet_row.case if sheet_row is not None else case
        title_id = target.ticket_id if (target and target.ticket_id) else "Ticket Details"
        self.setWindowTitle(f"Ticket Details — {title_id}")
        self.resize(780, 700)
        self.setMinimumSize(460, 420)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        self.panel = TicketDetailPanel(theme=theme, show_expand_btn=False, parent=self)
        if sheet_row is not None:
            self.panel.set_sheet_row(sheet_row)
        elif case is not None:
            self.panel.set_local_case(case)
        self.panel.loadToQuickCaseRequested.connect(self._on_load)
        self.panel.copyExcelMainRequested.connect(self._on_copy_ap)
        self.panel.copyExcelFollowupRequested.connect(self._on_copy_fu)
        outer.addWidget(self.panel, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setMinimumHeight(32)
        close_btn.clicked.connect(self.accept)
        foot.addWidget(close_btn)
        outer.addLayout(foot)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=120, start_opacity=0.75)

    def _on_load(self) -> None:
        self.requested_action = "load"
        self.accept()

    def _on_copy_ap(self) -> None:
        self.requested_action = "copy_ap"
        pulse_widget(self.panel.btn_copy_ap, "ok", self._theme, duration_ms=360, radius=5.0)
        self.accept()

    def _on_copy_fu(self) -> None:
        self.requested_action = "copy_fu"
        self.accept()
