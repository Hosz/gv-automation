"""Real-time QA guardrail evaluator derived from Backlog Cases reviewer checks & PDF runbooks."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import ESCALATED_TO_OPTIONS
from app.db.models import CaseRecord, SheetCaseRow
from app.services.template_engine import extract_placeholders

_PROVIDER_LEAK_RE = re.compile(
    r"\b(provider request|provider response|full log|internal player id|internal account id)\b",
    re.IGNORECASE,
)
_PROMISE_RE = re.compile(
    r"\b(will be fixed (in|within|by)|guaranteed|will credit|balance will be corrected|promise)\b",
    re.IGNORECASE,
)
_FRAUD_IMPLY_RE = re.compile(
    r"\b(committed fraud|player is cheating|fraudster|guilty of fraud)\b",
    re.IGNORECASE,
)
_WAITING_WORD_RE = re.compile(r"\b(waiting|pending)\b", re.IGNORECASE)


@dataclass
class GuardrailAlert:
    level: str  # "error" | "warning" | "ok"
    code: str
    message: str


def _parse_amount(raw: str) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    cleaned = re.sub(r"[^\d.,-]", "", text)
    if not cleaned:
        return None
    # Handle both 5,000.00 and 5.000,00
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 2:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def evaluate_case_guardrails(
    case: CaseRecord,
    open_sheet_matches: list[SheetCaseRow] | None = None,
) -> list[GuardrailAlert]:
    """Run all automated QA rules from the reviewer sheet and runbooks against a CaseRecord."""
    alerts: list[GuardrailAlert] = []

    # 0. Duplicate open ticket check against read-only synced spreadsheet
    if open_sheet_matches:
        first = open_sheet_matches[0]
        rows_str = ", ".join(f"Row {m.excel_row_number}" for m in open_sheet_matches[:3])
        alerts.append(
            GuardrailAlert(
                "warning",
                "DUPLICATE_OPEN_TICKET",
                f"Ticket '{case.ticket_id}' is already {first.case.case_state} in spreadsheet ({rows_str} — {first.case.team_member}). Keep only one row open!",
            )
        )

    # 1. Unfilled placeholders in Conclusion / Reasoning / Issue Summary
    unfilled = extract_placeholders(case.issue_summary, case.reasoning, case.conclusion)
    # Allow intentional screenshot marker `[Round History Screenshot]` only as a soft reminder
    hard_unfilled = [u for u in unfilled if "screenshot" not in u.lower()]
    if hard_unfilled:
        tokens = ", ".join(f"[{u}]" for u in hard_unfilled[:4])
        alerts.append(
            GuardrailAlert(
                "error",
                "UNFILLED_PLACEHOLDER",
                f"Unfilled placeholder(s) remaining: {tokens}",
            )
        )

    # 2. Missing key mandatory fields
    missing_core: list[str] = []
    if not case.ticket_id.strip():
        missing_core.append("Ticket ID")
    if not case.operator_name.strip():
        missing_core.append("Operator")
    if not case.issue_summary.strip():
        missing_core.append("Issue summary")
    if not case.conclusion.strip():
        missing_core.append("Conclusion")
    if missing_core:
        alerts.append(
            GuardrailAlert(
                "warning",
                "MISSING_MANDATORY",
                f"Missing mandatory fields: {', '.join(missing_core)}",
            )
        )

    # 2b. Escalated to must strictly match Excel's 2 valid dropdown options (or blank)
    if case.escalated_to.strip() and case.escalated_to.strip() not in ESCALATED_TO_OPTIONS:
        alerts.append(
            GuardrailAlert(
                "error",
                "INVALID_ESCALATED_TO",
                "Escalated to must be blank, 'Provider', or 'Internal Team (Alex / Genimir / Pedro)' (never a specific provider name).",
            )
        )

    # 3. Money / balance involved must be escalated (Reviewer top-2 failed check!)
    is_escalated = bool(case.escalated_to.strip()) or case.actions_taken == "Escalated"
    if case.money_involved == "Yes" and not is_escalated:
        # Exception: Evolution under 5k legitimacy decline does not escalate
        amt = _parse_amount(case.amount_eur)
        is_evo_under_5k = (
            "evolution" in (case.provider or "").lower()
            and amt is not None
            and abs(amt) < 5000
            and "legitimacy" in (case.issue_summary or "").lower()
        )
        if not is_evo_under_5k:
            alerts.append(
                GuardrailAlert(
                    "error",
                    "MONEY_NOT_ESCALATED",
                    "Money/balance involved is Yes, but case is not escalated (Runbook: always escalate balance discrepancies).",
                )
            )

    # 4. General issue (>= 3 operators affected) must be escalated
    if case.operators_affected.strip().isdigit() and int(case.operators_affected.strip()) >= 3:
        if not is_escalated:
            alerts.append(
                GuardrailAlert(
                    "error",
                    "GENERAL_ISSUE_NOT_ESCALATED",
                    "3+ operators affected: escalate immediately as a general incident.",
                )
            )

    # 5. Evolution 5,000 USD/EUR threshold check
    if "evolution" in (case.provider or "").lower():
        amt = _parse_amount(case.amount_eur)
        if amt is not None and 0 < abs(amt) < 5000 and is_escalated:
            alerts.append(
                GuardrailAlert(
                    "warning",
                    "EVO_THRESHOLD_5K",
                    f"Evolution threshold warning: {amt:,.2f} is below the 5,000 EUR/USD Risk Team minimum.",
                )
            )

    # 6. Closed case whose Column O note still says waiting/pending (13 occurrences in CSV!)
    if case.case_state == "Closed" and _WAITING_WORD_RE.search(case.current_situation or ""):
        alerts.append(
            GuardrailAlert(
                "warning",
                "CLOSED_BUT_WAITING",
                "Case State is Closed, but Current Ticket Situation still mentions 'waiting/pending' (Excel Follow-up Check flags this).",
            )
        )

    # 7. Open Live case missing follow-up fields (Columns AS-AZ)
    if case.is_open_live():
        missing_fu: list[str] = []
        if not case.why_unresolved.strip():
            missing_fu.append("Why unresolved")
        if not case.next_action.strip():
            missing_fu.append("Next action")
        if not case.owner_next_step.strip():
            missing_fu.append("Owner")
        if missing_fu:
            alerts.append(
                GuardrailAlert(
                    "warning",
                    "MISSING_FOLLOWUP",
                    f"Open Live case requires Follow-up (AS-AZ): {', '.join(missing_fu)}",
                )
            )

    # 8. Privacy / Communication checks on Conclusion reply
    reply = case.conclusion or ""
    if _PROVIDER_LEAK_RE.search(reply):
        alerts.append(
            GuardrailAlert(
                "error",
                "PROVIDER_DATA_LEAK",
                "Reply mentions internal provider data (Provider Request/Response, Full Log, or Internal Player ID). Never share with operator!",
            )
        )
    if _PROMISE_RE.search(reply):
        alerts.append(
            GuardrailAlert(
                "warning",
                "UNCONFIRMED_PROMISE",
                "Reply appears to promise a fix, timeline, or balance correction. Promise next update instead.",
            )
        )
    if _FRAUD_IMPLY_RE.search(reply):
        alerts.append(
            GuardrailAlert(
                "error",
                "FRAUD_IMPLIED",
                "Never state or imply that a player committed fraud in client communication.",
            )
        )

    if not alerts:
        alerts.append(
            GuardrailAlert(
                "ok",
                "ALL_CLEAR",
                "QA Check passed: mandatory fields ready. Verify screenshots exclude provider logs before sending.",
            )
        )

    return alerts
