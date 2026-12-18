"""Structured prompts and JSON schemas for GV Support Desk AI tasks."""

from __future__ import annotations

from typing import Any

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
            "description": "Set to 'Yes' if money/balance/payout/net win is involved, 'No' if clearly non-monetary, or empty string '' if unclear.",
        },
        "operator_msg_time": {"type": "string"},
        "issue_summary": {"type": "string"},
        "suggested_scenario_code": {"type": "string"},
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
) -> AIRequest:
    """Build a structured JSON extraction request from a raw Teams/operator message."""
    scenario_lines = "\n".join(
        f"  - {sc.code}: {sc.title} (category={sc.category})"
        for sc in scenarios
        if sc.code
    )
    ops_csv = ", ".join(operators[:40])
    provs_csv = ", ".join(providers[:30])

    system_prompt = (
        "You are an L1/NOC iGaming technical support assistant extracting structured ticket fields "
        "from a raw operator message (Microsoft Teams or ticket text).\n"
        "IMPORTANT: Do NOT call any tools, run commands, or read any files. Respond directly in one turn "
        "strictly matching the JSON schema.\n"
        "Rules:\n"
        "1. Never invent IDs, ticket numbers, names, or amounts not present in the input. Use empty string \"\" if absent.\n"
        "2. Normalize operator_name and provider to match the Known Lists when clearly referring to one of them.\n"
        "3. If a Teams chat/operator name is mentioned without a ticket code like P-1234, format ticket_id as "
        "'Teams - <Operator/Channel>' only if clearly identifiable, else \"\".\n"
        "4. operator_msg_time must be HH:MM (24h) if a timestamp appears in the message, otherwise \"\".\n"
        "5. Set money_involved to 'Yes' if balance discrepancy, missing payout, refund, or net win legitimacy check is mentioned; otherwise \"\".\n"
        "6. amount_eur should contain only the numeric value (e.g. '5400' or '125.50') if a monetary amount is mentioned, else \"\".\n"
        "7. issue_summary should be a concise 3-10 word English summary for Excel Column I.\n"
        "8. suggested_scenario_code MUST be one of the exact scenario codes listed below if clearly matching, otherwise \"\".\n"
        "9. confidence_note must be one short sentence summarizing what was extracted.\n\n"
        f"Known Operators: {ops_csv}\n"
        f"Known Providers: {provs_csv}\n"
        f"Available Scenarios:\n{scenario_lines}"
    )

    return AIRequest(
        task="extract_ticket_fields",
        user_input=raw_message.strip(),
        system_prompt=system_prompt,
        json_schema=TICKET_EXTRACTION_SCHEMA,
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
