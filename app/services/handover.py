"""Generators for Onboarding Guide Template 3 (Escalation), Template 4 (Shift Handover), and CSV backup."""

from __future__ import annotations

import csv
import io
from typing import Sequence

from app.config import FOLLOWUP_COLUMNS, MANDATORY_COLUMNS, OPTIONAL_COLUMNS
from app.db.models import CaseRecord


def generate_shift_handover(cases: Sequence[CaseRecord]) -> str:
    """Build Onboarding Guide Template 4: Shift Handover from shift queue records."""
    open_cases = [c for c in cases if c.case_state in {"Open", "In Progress", "Pending"}]
    closed_cases = [c for c in cases if c.case_state == "Closed"]

    lines: list[str] = ["Open:"]
    if open_cases:
        for c in open_cases:
            owner = c.owner_next_step or c.escalated_to or "Team"
            pending = c.why_unresolved or c.current_situation or c.case_state
            lines.append(
                f"- {c.ticket_id} ({c.operator_name}) — {c.issue_summary} | Owner: {owner} | Pending: {pending}"
            )
    else:
        lines.append("- None")

    lines.append("")
    lines.append("Watching:")
    lines.append("- No recurring alerts flagged.")

    lines.append("")
    lines.append("Done:")
    if closed_cases:
        for c in closed_cases:
            how = c.actions_taken or "Resolved"
            time_note = f" | {c.current_situation}" if c.current_situation else ""
            lines.append(
                f"- {c.ticket_id} ({c.operator_name}) — {c.issue_summary} ({how}{time_note})"
            )
    else:
        lines.append("- None")

    lines.append("")
    lines.append("Follow-ups:")
    followups = [c for c in open_cases if c.next_action.strip()]
    if followups:
        for c in followups:
            lines.append(f"- {c.ticket_id} ({c.operator_name}): {c.next_action.strip()}")
    else:
        lines.append("- None")

    return "\n".join(lines)


def generate_escalation_template(case: CaseRecord) -> str:
    """Build Onboarding Guide Template 3: Escalation pre-filled with case fields."""
    summary_parts = [case.issue_summary or "[what is failing]"]
    if case.game_name:
        summary_parts.append(f"on {case.game_name}")
    if case.operator_name:
        summary_parts.append(f"for {case.operator_name}")
    if case.operator_msg_time:
        summary_parts.append(f"(reported at {case.operator_msg_time} BRT)")
    summary = " ".join(summary_parts)

    ops_count = case.operators_affected.strip() or "1"
    impact = f"{ops_count} operator(s) affected ({case.operator_name or 'N/A'})"
    if case.money_involved == "Yes":
        amt = f" — Amount: {case.amount_eur} EUR" if case.amount_eur.strip() else ""
        impact += f" | Money/balance involved{amt}"

    ev_parts: list[str] = []
    if case.ticket_id:
        ev_parts.append(f"Ticket: {case.ticket_id}")
    if case.player_id:
        ev_parts.append(f"Player ID: {case.player_id}")
    if case.round_id:
        ev_parts.append(f"Round/Session ID: {case.round_id}")
    if case.provider:
        ev_parts.append(f"Provider: {case.provider}")
    if case.where_issue_sits:
        ev_parts.append(f"Where issue sits: {case.where_issue_sits}")
    evidence = " | ".join(ev_parts) if ev_parts else "[error codes, log lines, request/response, screenshots, session references]"

    checks_done = case.reasoning or "[service status, logs reviewed, whether others are affected]"
    actions_taken = (
        f"{case.actions_taken or 'Reviewed logs'}"
        + (f" — {case.current_situation}" if case.current_situation else "")
    )
    target = case.escalated_to or "responsible team"
    request = case.next_action or f"Please investigate and advise next steps ({target})."

    return (
        f"Summary: {summary}\n"
        f"Impact: {impact}\n"
        f"Evidence: {evidence}\n"
        f"Checks done: {checks_done}\n"
        f"Actions taken: {actions_taken}\n"
        f"Request: {request}"
    )


def export_cases_to_csv(cases: Sequence[CaseRecord]) -> str:
    """Export cases to UTF-8 CSV with Mandatory, Optional, and Follow-up columns."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(MANDATORY_COLUMNS + OPTIONAL_COLUMNS + FOLLOWUP_COLUMNS)
    for c in cases:
        writer.writerow(c.mandatory_values() + c.optional_values() + c.followup_values())
    return buf.getvalue()
