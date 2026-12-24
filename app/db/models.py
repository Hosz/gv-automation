"""Domain dataclasses for GV Support Desk."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.config import normalize_escalated_to


@dataclass
class Scenario:
    id: int | None = None
    code: str = ""
    title: str = ""
    category: str = "Round"  # Round | Launch | Fraud | Escalation | General
    starred: bool = False
    default_case_state: str = "Closed"
    default_actions_taken: str = "Solved by me"
    default_escalated_to: str = ""
    default_issue_summary: str = ""
    default_reasoning: str = ""
    response_template: str = ""
    runbook_tip: str = ""
    default_where_sits: str = ""
    default_provider: str = ""
    default_stage: str = "Resolved"
    default_why_unresolved: str = ""
    default_next_action: str = ""
    default_priority: str = "Normal"
    is_money_related: bool = False
    sort_order: int = 0

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "title": self.title,
            "category": self.category,
            "starred": self.starred,
            "default_case_state": self.default_case_state,
            "default_actions_taken": self.default_actions_taken,
            "default_escalated_to": self.default_escalated_to,
            "default_issue_summary": self.default_issue_summary,
            "default_reasoning": self.default_reasoning,
            "response_template": self.response_template,
            "runbook_tip": self.runbook_tip,
            "default_where_sits": self.default_where_sits,
            "default_provider": self.default_provider,
            "default_stage": self.default_stage,
            "default_why_unresolved": self.default_why_unresolved,
            "default_next_action": self.default_next_action,
            "default_priority": self.default_priority,
            "is_money_related": self.is_money_related,
            "sort_order": self.sort_order,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Scenario:
        return cls(
            id=data.get("id"),
            code=str(data.get("code", "")),
            title=str(data.get("title", "")),
            category=str(data.get("category", "General")),
            starred=bool(data.get("starred", False)),
            default_case_state=str(data.get("default_case_state", "Closed")),
            default_actions_taken=str(data.get("default_actions_taken", "Solved by me")),
            default_escalated_to=str(data.get("default_escalated_to", "")),
            default_issue_summary=str(data.get("default_issue_summary", "")),
            default_reasoning=str(data.get("default_reasoning", "")),
            response_template=str(data.get("response_template", "")),
            runbook_tip=str(data.get("runbook_tip", "")),
            default_where_sits=str(data.get("default_where_sits", "")),
            default_provider=str(data.get("default_provider", "")),
            default_stage=str(data.get("default_stage", "Resolved")),
            default_why_unresolved=str(data.get("default_why_unresolved", "")),
            default_next_action=str(data.get("default_next_action", "")),
            default_priority=str(data.get("default_priority", "Normal")),
            is_money_related=bool(data.get("is_money_related", False)),
            sort_order=int(data.get("sort_order", 0)),
        )


@dataclass
class CaseRecord:
    id: int | None = None
    scenario_code: str = ""
    # Mandatory A-P (16 columns)
    shift_date: str = ""
    case_date: str = ""
    shift: str = "19:00-03:00"
    team_member: str = ""
    ticket_id: str = ""
    case_type: str = "Live"
    case_state: str = "Closed"
    operator_name: str = ""
    issue_summary: str = ""
    actions_taken: str = "Solved by me"
    reasoning: str = ""
    conclusion: str = ""
    escalated_to: str = ""
    recorded: str = "Yes"
    current_situation: str = ""
    estimated_resolution_time: str = ""
    # Column O builder helper timestamps
    operator_msg_time: str = ""
    action_time: str = ""
    situation_stage: str = "Resolved"
    # Optional Q-Z (10 columns)
    provider: str = ""
    session_or_round_id_included: str = ""
    time_in_utc_included: str = ""
    error_text_included: str = ""
    operators_affected: str = ""
    scope_checked: str = ""
    where_issue_sits: str = ""
    money_involved: str = ""
    amount_eur: str = ""
    known_outcome: str = ""
    # Open-Case Follow-up AS-AZ (8 columns)
    priority: str = "Low"
    escalate_now: str = "No"
    why_unresolved: str = ""
    next_action: str = ""
    follow_up_customer: str = "No"
    next_update_due: str = ""
    owner_next_step: str = "Next shift"
    last_updated: str = ""
    # Auxiliary fields (for templates / escalation / search)
    player_id: str = ""
    round_id: str = ""
    game_name: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def is_open_live(self) -> bool:
        return self.case_type == "Live" and self.case_state in {"Open", "In Progress", "Pending"}

    def mandatory_values(self) -> list[str]:
        """Exact 16 values matching Excel columns A through P."""
        return [
            self.shift_date,
            self.case_date,
            self.shift,
            self.team_member,
            self.ticket_id,
            self.case_type,
            self.case_state,
            self.operator_name,
            self.issue_summary,
            self.actions_taken,
            self.reasoning,
            self.conclusion,
            normalize_escalated_to(self.escalated_to),
            self.recorded,
            "" if self.case_type == "Practice" else self.current_situation,
            self.estimated_resolution_time,
        ]

    def optional_values(self) -> list[str]:
        """Exact 10 values matching Excel columns Q through Z."""
        return [
            self.provider,
            self.session_or_round_id_included,
            self.time_in_utc_included,
            self.error_text_included,
            self.operators_affected,
            self.scope_checked,
            self.where_issue_sits,
            self.money_involved,
            self.amount_eur,
            self.known_outcome,
        ]

    def followup_values(self) -> list[str]:
        """Exact 8 values matching Excel columns AS through AZ."""
        return [
            self.priority,
            self.escalate_now,
            self.why_unresolved,
            self.next_action,
            self.follow_up_customer,
            self.next_update_due,
            self.owner_next_step,
            self.last_updated,
        ]


@dataclass
class AppSettings:
    team_member: str = "Murilo Santos"
    default_shift: str = "19:00-03:00"
    theme: str = "dark"  # dark | light
    clipboard_mode: str = "tsv_only"  # tsv_only | tsv_single_line | html_and_tsv
    include_optional_on_copy: bool = False
    sheet_watch_dir: str = ""
    ai_enabled: bool = True
    ai_mode: str = "cli"  # cli | api
    ai_cli_command: str = "agy --model gemini-4-hydrogen-low"
    ai_api_endpoint: str = ""
    ai_api_model: str = ""
    ai_use_sheet_memory: bool = True
    ai_notify_sheet_learning: bool = True
    # Excel Online (Microsoft Graph read-only live sync)
    excel_client_id: str = ""
    excel_tenant_id: str = "common"  # common | organizations | <corporate-tenant-id>
    excel_share_url: str = ""
    excel_sheet_name: str = ""  # blank = auto-detect Case Log / Backlog Cases
    excel_poll_enabled: bool = True
    excel_poll_interval_sec: int = 30
    excel_account_email: str = ""
    # App update scanner preferences
    auto_check_updates: bool = True
    skipped_update_version: str = ""


@dataclass
class SheetCaseRow:
    """Read-only row parsed from the original Backlog Cases (.xlsx / .csv) spreadsheet."""

    excel_row_number: int
    case: CaseRecord
    row_check: str = ""
    followup_check: str = ""
    reviewer_result: str = ""
    first_failed_check: str = ""
    reviewer_notes: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)  # (column/field label, url)

    def has_sheet_alert(self) -> bool:
        fu = (self.followup_check or "").strip().lower()
        return bool(fu) and fu != "ok"


@dataclass
class KnowledgeCase:
    """Indexed Backlog Cases record stored in SQLite for AI few-shot retrieval & delta learning."""

    id: int | None = None
    fingerprint: str = ""
    excel_row_number: int = 0
    shift_date: str = ""
    ticket_id: str = ""
    case_type: str = "Live"
    case_state: str = "Closed"
    operator_name: str = ""
    provider: str = ""
    issue_summary: str = ""
    actions_taken: str = ""
    reasoning: str = ""
    conclusion: str = ""
    escalated_to: str = ""
    where_issue_sits: str = ""
    current_situation: str = ""
    reviewer_result: str = ""
    first_failed_check: str = ""
    reviewer_notes: str = ""
    followup_check: str = ""
    analyzed_by_ai: bool = False
    synced_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class LearnedRule:
    """Human-approved QA/workflow lesson learned from spreadsheet feedback & injected into AI prompts."""

    id: int | None = None
    title: str = ""
    category: str = "QA"  # QA | Communication | Escalation | Workflow
    rule_text: str = ""
    source_summary: str = ""
    active: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class AIFeedbackRun:
    """Audit history entry for an AI Sheet Learning run."""

    id: int | None = None
    ran_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    source_label: str = ""
    rows_analyzed: int = 0
    summary: str = ""
    new_scenarios_applied: int = 0
    updated_scenarios_applied: int = 0
    lookups_applied: int = 0
    rules_applied: int = 0


@dataclass
class DiagnosticItem:
    id: str
    playbook: str  # Game Launch Issues | Game Round Issues | Game Round Check Request
    symptom: str
    probable_side: str  # Operator Side | Provider Side | Games Valley Side | Unclear / Escalate
    tag: str
    next_steps: list[str]
    escalation_rule: str
    suggested_scenario_code: str


@dataclass
class GlossaryEntry:
    term: str
    section: str
    meaning: str
