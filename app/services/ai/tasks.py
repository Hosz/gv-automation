"""Structured prompts and JSON schemas for GV Support Desk AI tasks (text + screenshots)."""

from __future__ import annotations

from typing import Any

from app.config import ACTIONS_TAKEN_OPTIONS, CASE_STATES, WHERE_ISSUE_SITS_OPTIONS
from app.db.models import Scenario
from app.services.ai.base import AIRequest

TICKET_EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ticket_id": {"type": "string"},
        "operator_name": {"type": "string"},
        "provider": {"type": "string"},
        "player_id": {"type": "string"},
        "round_id": {"type": "string"},
        "game_name": {"type": "string"},
        "amount_eur": {"type": "string"},
        "money_involved": {
            "type": "string",
            "description": "Use 'Yes' if money/balance/payout/net win is involved, 'No' if clearly non-monetary, or '' if unclear.",
        },
        "operator_msg_time": {"type": "string"},
        "issue_summary": {"type": "string"},
        "suggested_scenario_code": {"type": "string"},
        "case_state": {
            "type": "string",
            "description": "Optional: 'Closed', 'In Progress', 'Pending', 'Open', or '' if not determined from context.",
        },
        "actions_taken": {
            "type": "string",
            "description": "Optional normalized Actions Taken option from the provided list, or '' if not determined.",
        },
        "escalated_to": {"type": "string"},
        "where_issue_sits": {
            "type": "string",
            "description": "Optional: 'Operator', 'Provider', 'Games Valley', 'Unclear', or ''.",
        },
        "reasoning": {
            "type": "string",
            "description": "Optional concise English technical justification for Excel Column K when analyst notes or log screenshots explain the findings; otherwise ''.",
        },
        "conclusion_draft": {
            "type": "string",
            "description": "Optional guardrail-safe formal English client reply for Teams/Column L ONLY when analyst notes/screenshots provide custom findings or instructions; leave '' to use the matched scenario template verbatim.",
        },
        "next_action": {
            "type": "string",
            "description": "Optional follow-up next action (Column AV) if case stays Open/In Progress/Pending; otherwise ''.",
        },
        "confidence_note": {"type": "string"},
    },
    "required": [
        "ticket_id",
        "operator_name",
        "provider",
        "player_id",
        "round_id",
        "game_name",
        "amount_eur",
        "money_involved",
        "operator_msg_time",
        "issue_summary",
        "suggested_scenario_code",
        "case_state",
        "actions_taken",
        "escalated_to",
        "where_issue_sits",
        "reasoning",
        "conclusion_draft",
        "next_action",
        "confidence_note",
    ],
    "additionalProperties": False,
}


def build_extract_ticket_request(
    raw_message: str,
    *,
    scenarios: list[Scenario],
    operators: list[str],
    providers: list[str],
    analyst_context: str = "",
    image_paths: list[str] | None = None,
) -> AIRequest:
    """Build a structured JSON extraction request from Teams text, analyst notes, and/or screenshots."""
    imgs = [p for p in (image_paths or []) if p]
    scenario_lines = "\n".join(
        f"  - {sc.code}: {sc.title} (category={sc.category})"
        for sc in scenarios
        if sc.code
    )
    ops_csv = ", ".join(operators[:40])
    provs_csv = ", ".join(providers[:30])
    states_csv = ", ".join(CASE_STATES)
    actions_csv = ", ".join(ACTIONS_TAKEN_OPTIONS)
    where_csv = ", ".join(w for w in WHERE_ISSUE_SITS_OPTIONS if w)

    if imgs:
        tool_policy = (
            "IMPORTANT: Attached screenshot file path(s) are listed under 'Attached Screenshots'. "
            "You MUST call read_file on EVERY attached screenshot image first to read all visible IDs, "
            "timestamps, operator/game/provider names, error messages, and transaction logs. "
            "Do NOT read any other files and do NOT run any shell commands."
        )
    else:
        tool_policy = (
            "IMPORTANT: Do NOT call any tools, run commands, or read any files. "
            "Respond directly in one turn strictly matching the JSON schema."
        )

    system_prompt = (
        "You are an L1/NOC iGaming technical support assistant extracting structured ticket fields "
        "and optional case drafting from operator messages, analyst investigation notes (which may be in Portuguese or English), "
        "and/or attached screenshots (Teams chats, Backoffice logs, error dialogs).\n"
        f"{tool_policy}\n"
        "Rules:\n"
        "1. Never invent IDs, ticket numbers, names, or amounts not present in the text or screenshots. Use \"\" if absent.\n"
        "2. Normalize operator_name and provider to match the Known Lists when clearly referring to one of them.\n"
        "3. If a Teams chat/operator name is mentioned without a ticket code like P-1234, format ticket_id as "
        "'Teams - <Operator/Channel>' only if clearly identifiable, else \"\".\n"
        "4. operator_msg_time must be HH:MM (24h) if a timestamp appears, otherwise \"\".\n"
        "5. Set money_involved to 'Yes' if balance discrepancy, missing payout, refund, or net win legitimacy check is mentioned; otherwise \"\".\n"
        "6. amount_eur should contain only the numeric value (e.g. '5400' or '125.50') if a monetary amount is mentioned, else \"\".\n"
        "7. issue_summary should be a concise 3-10 word English summary for Excel Column I.\n"
        "8. suggested_scenario_code MUST be one of the exact scenario codes listed below if clearly matching, otherwise \"\".\n"
        "9. When analyst notes or Backoffice log screenshots explain investigation findings/outcome:\n"
        f"   - Set case_state (one of: {states_csv}, or \"\"), actions_taken (one of: {actions_csv}, or \"\"), "
        f"escalated_to, where_issue_sits (one of: {where_csv}, or \"\"), and next_action if still open.\n"
        "   - Write a crisp English technical justification in 'reasoning' (Column K).\n"
        "   - Write a formal English client reply in 'conclusion_draft' (Column L) ONLY if analyst notes/screenshots provide specific custom context beyond a standard template. "
        "In 'conclusion_draft', STRICTLY NEVER leak 'Provider Request', 'Provider Response', 'Full Log', or 'Internal Player ID'; NEVER promise a fix timeline or credit; NEVER imply player fraud; and sign off neutrally with 'Best regards.' (never sign with the client operator's name).\n"
        "   - If ONLY a raw operator message was given (no analyst findings), leave case_state, actions_taken, reasoning, and conclusion_draft as \"\" so the matched scenario defaults apply cleanly.\n"
        "10. confidence_note must be one short sentence summarizing what was extracted (including from screenshots if attached).\n\n"
        f"Known Operators: {ops_csv}\n"
        f"Known Providers: {provs_csv}\n"
        f"Available Scenarios:\n{scenario_lines}"
    )

    sections: list[str] = []
    if raw_message.strip():
        sections.append("Operator Message (Teams / Ticket):\n" + raw_message.strip())
    if analyst_context.strip():
        sections.append("Analyst Notes / Extra Context:\n" + analyst_context.strip())
    if not sections and imgs:
        sections.append("Extract all visible ticket, log, and support case details from the attached screenshot(s).")

    return AIRequest(
        task="extract_ticket_fields",
        user_input="\n\n".join(sections),
        system_prompt=system_prompt,
        json_schema=TICKET_EXTRACTION_SCHEMA,
        image_paths=imgs,
    )


def build_polish_reply_request(
    draft_reply: str,
    *,
    tone: str = "standard",
    issue_summary: str = "",
    case_state: str = "",
    operator_name: str = "",
    escalated_to: str = "",
) -> AIRequest:
    """Build a guardrail-safe reply polishing request for the Conclusion field."""
    tone_guidance = {
        "concise": "Make the reply crisp, concise, and direct while remaining courteous.",
        "empathetic": "Use a warm, reassuring, empathetic tone while staying concise and professional.",
        "standard": "Use a clear, formal, calm, professional L1 technical support tone.",
    }.get(tone, "Use a clear, formal, calm, professional L1 technical support tone.")

    system_prompt = (
        "You are an L1/NOC technical support communication editor polishing an outbound client reply in English.\n"
        "IMPORTANT: Do NOT call any tools, run commands, or read any files. Respond directly in one turn.\n"
        f"Tone instruction: {tone_guidance}\n"
        "STRICT COMPLIANCE RULES (NEVER VIOLATE):\n"
        "1. Preserve ALL bracketed placeholders verbatim (e.g., [Player ID], [Round ID], [Game], [Time UTC], [Amount]).\n"
        "2. Preserve all concrete IDs, numbers, amounts, timestamps, and technical facts verbatim. Never invent facts.\n"
        "3. NEVER mention or leak internal provider logs ('Provider Request', 'Provider Response', 'Full Log', 'Internal Player ID').\n"
        "4. NEVER promise a fix timeframe, guaranteed resolution, or balance credit — promise an update when available instead.\n"
        "5. NEVER state or imply that a player committed fraud or cheated.\n"
        "6. Keep clean paragraph spacing (blank line between greeting, body paragraphs, and sign-off) for Teams and Excel.\n"
        "7. Sign off neutrally (e.g., 'Best regards.') — NEVER sign with the recipient operator's name (the operator is the client you are replying to).\n"
        "8. Output ONLY the final polished reply text. No markdown code fences, no preamble, no explanations."
    )

    return AIRequest(
        task="polish_reply",
        user_input=draft_reply.strip(),
        context={
            "Recipient Operator (client)": operator_name,
            "Issue Summary": issue_summary,
            "Case State": case_state,
            "Escalated To": escalated_to,
        },
        system_prompt=system_prompt,
    )
