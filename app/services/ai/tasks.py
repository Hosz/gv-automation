"""Structured prompts and JSON schemas for GV Support Desk AI tasks (text + screenshots)."""

from __future__ import annotations

from typing import Any

from app.config import (
    ACTIONS_TAKEN_OPTIONS,
    CASE_STATES,
    ESCALATED_TO_OPTIONS,
    WHERE_ISSUE_SITS_OPTIONS,
)
from app.db.models import KnowledgeCase, LearnedRule, Scenario
from app.services.ai.base import AIRequest

# Gemini / agy rejects empty strings ("") inside JSON Schema `enum` arrays with
# INVALID_ARGUMENT (code 400): `enum[0]: cannot be empty`. Use "None" as the
# non-empty sentinel and normalize it back to "" via `normalize_escalated_to`.
AI_ESCALATED_TO_ENUM: list[str] = [
    "None",
    *[opt for opt in ESCALATED_TO_OPTIONS if opt],
]

TICKET_EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ticket_id": {
            "type": "string",
            "description": "Backoffice ticket code (e.g. P-7072, C-3234, R-3592, D-1385, N-1909), External Ticket ID, or 'Teams - <Operator>' / 'Telegram - <Operator>'; '' if absent.",
        },
        "case_date": {
            "type": "string",
            "description": "Case / incident date in DD/MM/YYYY format (converted from Backoffice Start Date YYYY-MM-DD or earliest/bottom message date); '' if not visible.",
        },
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
        "escalated_to": {
            "type": "string",
            "enum": list(AI_ESCALATED_TO_ENUM),
            "description": "STRICTLY ONLY 'None', 'Provider', or 'Internal Team (Alex / Genimir / Pedro)'. Use 'None' when not escalated. NEVER put a provider name like 'Evolution' here.",
        },
        "where_issue_sits": {
            "type": "string",
            "description": "Optional: 'Operator', 'Provider', 'Games Valley', 'Unclear', or ''.",
        },
        "reasoning": {
            "type": "string",
            "description": "Optional VERY DIRECT 1-sentence English root cause or action taken for Excel Column K (max ~15-20 words, no filler, do not repeat the operator's request); otherwise ''.",
        },
        "conclusion_draft": {
            "type": "string",
            "description": "Optional guardrail-safe formal English client reply for Teams/Column L ONLY when analyst notes/screenshots provide custom findings beyond a standard template; use exact compact opening 'Hello Team!\\nThank you for reaching out.' and closing 'Please let us know if you need any further assistance!\\nBest regards.'; leave '' to use matched scenario template verbatim.",
        },
        "next_action": {
            "type": "string",
            "description": "Optional follow-up next action (Column AV) if case stays Open/In Progress/Pending; otherwise ''.",
        },
        "confidence_note": {"type": "string"},
    },
    "required": [
        "ticket_id",
        "case_date",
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


def _format_learned_rules_block(learned_rules: list[LearnedRule] | None) -> str:
    rules = [r for r in (learned_rules or []) if r.active and r.rule_text.strip()]
    if not rules:
        return ""
    lines = [
        f"  - [{r.category}] {r.title}: {r.rule_text.strip()}"
        for r in rules[:12]
    ]
    return "\n\nTeam-Approved QA Lessons Learned (from past reviewer feedback — strictly follow):\n" + "\n".join(lines)


def _format_similar_cases_block(similar_cases: list[KnowledgeCase] | None) -> str:
    cases = list(similar_cases or [])[:3]
    if not cases:
        return ""
    blocks: list[str] = []
    for idx, kc in enumerate(cases, start=1):
        conc_snip = kc.conclusion.strip().replace("\n", " ")
        if len(conc_snip) > 220:
            conc_snip = conc_snip[:217].rstrip() + "..."
        reas_snip = kc.reasoning.strip().replace("\n", " ")
        if len(reas_snip) > 180:
            reas_snip = reas_snip[:177].rstrip() + "..."
        rev_tag = f" | Reviewer={kc.reviewer_result}" if kc.reviewer_result else ""
        blocks.append(
            f"  Example {idx} (Row {kc.excel_row_number}, {kc.case_type}/{kc.case_state}{rev_tag}):\n"
            f"    Operator={kc.operator_name or 'N/A'} | Provider={kc.provider or 'N/A'} | Actions={kc.actions_taken or 'N/A'}\n"
            f"    Summary: {kc.issue_summary}\n"
            f"    Reasoning: {reas_snip}\n"
            f"    Reply excerpt: {conc_snip}"
        )
    return (
        "\n\nSimilar Approved Historical Cases from Backlog Sheet (use as style/classification reference, NEVER copy IDs):\n"
        + "\n".join(blocks)
    )


def build_extract_ticket_request(
    raw_message: str,
    *,
    scenarios: list[Scenario],
    operators: list[str],
    providers: list[str],
    analyst_context: str = "",
    image_paths: list[str] | None = None,
    similar_cases: list[KnowledgeCase] | None = None,
    learned_rules: list[LearnedRule] | None = None,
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

    rules_block = _format_learned_rules_block(learned_rules)
    similar_block = _format_similar_cases_block(similar_cases)

    system_prompt = (
        "You are an L1/NOC iGaming technical support assistant extracting structured ticket fields "
        "and optional case drafting from operator messages, analyst investigation notes (which may be in Portuguese or English), "
        "and/or attached screenshots (Teams/Telegram chats, Games Valley Backoffice Support Tickets, Backoffice logs, error dialogs).\n"
        f"{tool_policy}\n\n"
        "BACKOFFICE SUPPORT TICKET LAYOUT & CHRONOLOGY (CRITICAL):\n"
        "- A Games Valley Backoffice Support Ticket has 3 sections: (1) Issue Details, (2) Detect Issue, (3) Comments.\n"
        "- Issue Details fields are arranged in two columns:\n"
        "  Left: Category (e.g. 'Round inquiry'), Subject, Round ID, Transaction ID, Game Launch ID, Operator Session ID, Game ID, Assign User.\n"
        "  Right: Select Operator (map to operator_name), Severity (Low/Normal/Urgent), Source Category, External Ticket ID, Start Date (YYYY-MM-DD), End Date (YYYY-MM-DD), Player ID.\n"
        "- Backoffice ticket IDs look like P-7072, C-3234, R-3592, D-1385, T-3590, N-1909, U-2364, H-1434, O-2010, L-2963 (shown in the ticket header/title/table, or External Ticket ID).\n"
        "- MESSAGES ORDER IN BACKOFFICE IS ALWAYS BOTTOM-TO-TOP: the BOTTOM-MOST message is the OLDEST / original report (use it for the initial issue, original case_date, and operator_msg_time), and the TOP-MOST message is the NEWEST / latest reply or outcome (use it for current case_state, actions_taken, escalated_to, and final conclusion).\n\n"
        "Rules:\n"
        "1. Never invent IDs, ticket numbers, dates, names, or amounts not present in the text or screenshots. Use \"\" if absent.\n"
        "2. Normalize operator_name and provider to match the Known Lists when clearly referring to one of them.\n"
        "3. ALWAYS extract ticket_id when visible: prefer exact Backoffice ticket code (e.g. P-7072, C-3234, R-3592, D-1385, N-1909) or External Ticket ID; if from Teams/Telegram without a ticket code, use 'Teams - <Operator/Channel>' or 'Telegram - <Operator/Channel>'; else \"\".\n"
        "4. ALWAYS extract case_date in DD/MM/YYYY format when visible (convert Backoffice 'Start Date' YYYY-MM-DD -> DD/MM/YYYY, or use the earliest/bottom message date); else \"\".\n"
        "5. operator_msg_time must be HH:MM (24h) if a timestamp appears, otherwise \"\".\n"
        "6. Set money_involved to 'Yes' if balance discrepancy, missing payout, refund, or net win legitimacy check is mentioned; otherwise \"\".\n"
        "7. amount_eur should contain only the numeric value (e.g. '5400' or '125.50') if a monetary amount is mentioned, else \"\".\n"
        "8. issue_summary should be a concise 3-10 word English summary for Excel Column I.\n"
        "9. suggested_scenario_code MUST be one of the exact scenario codes listed below if clearly matching, otherwise \"\".\n"
        "10. STRICT ESCALATED_TO RULE: escalated_to MUST ONLY be 'None', 'Provider', or 'Internal Team (Alex / Genimir / Pedro)' (use 'None' when not escalated). "
        "NEVER put a specific provider name (like 'Evolution' or 'Pragmatic') in escalated_to — put the provider name in 'provider' and use 'Provider' in 'escalated_to'!\n"
        "11. When analyst notes or Backoffice ticket/log screenshots explain investigation findings or comment outcomes:\n"
        f"   - Set case_state (one of: {states_csv}, or \"\"), actions_taken (one of: {actions_csv}, or \"\"), "
        f"escalated_to (ONLY 'None', 'Provider', or 'Internal Team (Alex / Genimir / Pedro)'), where_issue_sits (one of: {where_csv}, or \"\"), and next_action if still open.\n"
        "   - Write a VERY DIRECT, concise 1-sentence English root cause / action taken in 'reasoning' (Column K, max ~15-20 words). Do NOT repeat the operator's request and do NOT over-explain.\n"
        "   - Write a formal English client reply in 'conclusion_draft' (Column L) ONLY if analyst notes/screenshots provide specific custom context beyond a standard template. "
        "Format 'conclusion_draft' compactly as:\n"
        "     Hello Team!\n"
        "     Thank you for reaching out.\n\n"
        "     [concise body]\n\n"
        "     Please let us know if you need any further assistance!\n"
        "     Best regards.\n"
        "     STRICTLY NEVER leak 'Provider Request', 'Provider Response', 'Full Log', or 'Internal Player ID'; NEVER promise a fix timeline or credit; NEVER imply player fraud; and NEVER sign with the client operator's name.\n"
        "   - If ONLY a raw initial operator message was given (no investigation findings/comments), leave case_state, actions_taken, reasoning, and conclusion_draft as \"\" (and set escalated_to to 'None') so the matched scenario defaults apply cleanly.\n"
        "12. confidence_note must be one short sentence summarizing what was extracted (including from screenshots if attached).\n\n"
        f"Known Operators: {ops_csv}\n"
        f"Known Providers: {provs_csv}\n"
        f"Available Scenarios:\n{scenario_lines}"
        f"{rules_block}"
        f"{similar_block}"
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
    learned_rules: list[LearnedRule] | None = None,
) -> AIRequest:
    """Build a guardrail-safe reply polishing request for the Conclusion field."""
    tone_guidance = {
        "concise": "Make the reply crisp, concise, and direct while remaining courteous.",
        "empathetic": "Use a warm, reassuring, empathetic tone while staying concise and professional.",
        "standard": "Use a clear, formal, calm, professional L1 technical support tone.",
    }.get(tone, "Use a clear, formal, calm, professional L1 technical support tone.")

    rules_block = _format_learned_rules_block(learned_rules)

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
        "6. Use this exact compact opening and closing format (no blank line inside the opening or inside the closing):\n"
        "   Hello Team!\n"
        "   Thank you for reaching out.\n\n"
        "   [body paragraphs separated by a single blank line]\n\n"
        "   Please let us know if you need any further assistance!\n"
        "   Best regards.\n"
        "7. NEVER sign with the recipient operator's name (the operator is the client you are replying to).\n"
        "8. Output ONLY the final polished reply text. No markdown code fences, no preamble, no explanations."
        f"{rules_block}"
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


SHEET_LEARNING_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "executive_summary": {
            "type": "string",
            "description": "Concise 2-4 sentence summary of the main patterns, reviewer pitfalls, and recommendations discovered.",
        },
        "new_scenarios": {
            "type": "array",
            "description": "0 to 5 genuinely recurring support scenarios present in the spreadsheet that are NOT already covered by existing scenarios.",
            "items": {
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "default_case_state": {"type": "string"},
                    "default_actions_taken": {"type": "string"},
                    "default_escalated_to": {
                        "type": "string",
                        "enum": list(AI_ESCALATED_TO_ENUM),
                        "description": "STRICTLY ONLY 'None', 'Provider', or 'Internal Team (Alex / Genimir / Pedro)'. Use 'None' when not escalated.",
                    },
                    "default_where_sits": {"type": "string"},
                    "default_provider": {"type": "string"},
                    "default_issue_summary": {"type": "string"},
                    "default_reasoning": {"type": "string"},
                    "response_template": {"type": "string"},
                    "runbook_tip": {"type": "string"},
                    "is_money_related": {"type": "boolean"},
                    "evidence_count": {"type": "integer"},
                    "rationale": {"type": "string"},
                },
                "required": [
                    "code",
                    "title",
                    "category",
                    "default_case_state",
                    "default_actions_taken",
                    "default_escalated_to",
                    "default_where_sits",
                    "default_provider",
                    "default_issue_summary",
                    "default_reasoning",
                    "response_template",
                    "runbook_tip",
                    "is_money_related",
                    "evidence_count",
                    "rationale",
                ],
                "additionalProperties": False,
            },
        },
        "scenario_improvements": {
            "type": "array",
            "description": "0 to 5 targeted refinements to EXISTING scenarios (by exact target_code) grounded in spreadsheet cases or reviewer notes.",
            "items": {
                "type": "object",
                "properties": {
                    "target_code": {"type": "string"},
                    "target_title": {"type": "string"},
                    "suggested_runbook_tip": {"type": "string"},
                    "suggested_reasoning_improvement": {"type": "string"},
                    "suggested_template_improvement": {"type": "string"},
                    "rationale": {"type": "string"},
                },
                "required": [
                    "target_code",
                    "target_title",
                    "suggested_runbook_tip",
                    "suggested_reasoning_improvement",
                    "suggested_template_improvement",
                    "rationale",
                ],
                "additionalProperties": False,
            },
        },
        "learned_rules": {
            "type": "array",
            "description": "0 to 5 actionable QA/workflow rules derived from reviewer feedback (Needs work / Fail / Follow-up check alerts) not already in Existing Learned Rules.",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "rule_text": {"type": "string"},
                    "source_summary": {"type": "string"},
                },
                "required": ["title", "category", "rule_text", "source_summary"],
                "additionalProperties": False,
            },
        },
        "suggested_operators": {
            "type": "array",
            "description": "Canonical normalized operator names appearing in the sheet that should be added to Known Operators (avoid casing duplicates).",
            "items": {"type": "string"},
        },
        "suggested_providers": {
            "type": "array",
            "description": "Canonical normalized provider names appearing in the sheet that should be added to Known Providers (avoid casing duplicates).",
            "items": {"type": "string"},
        },
    },
    "required": [
        "executive_summary",
        "new_scenarios",
        "scenario_improvements",
        "learned_rules",
        "suggested_operators",
        "suggested_providers",
    ],
    "additionalProperties": False,
}


def build_sheet_learning_request(
    cases: list[KnowledgeCase],
    *,
    scenarios: list[Scenario],
    existing_rules: list[LearnedRule],
    operators: list[str],
    providers: list[str],
    top_failed_checks: list[tuple[str, int]] | None = None,
    top_followup_alerts: list[tuple[str, int]] | None = None,
    unlisted_operators: list[tuple[str, int]] | None = None,
    unlisted_providers: list[tuple[str, int]] | None = None,
    analysis_mode: str = "delta",
) -> AIRequest:
    """Build a structured AI batch-learning request over Backlog Cases rows and reviewer patterns."""
    scenario_lines = "\n".join(
        f"  - {sc.code} [{sc.category}]: {sc.title} | Summary='{sc.default_issue_summary}' | Tip='{sc.runbook_tip[:100]}'"
        for sc in scenarios
        if sc.code
    )
    rules_lines = "\n".join(
        f"  - [{r.category}] {r.title}: {r.rule_text}"
        for r in existing_rules
    ) or "  (none yet)"

    failed_str = (
        ", ".join(f"{name} ({cnt}x)" for name, cnt in (top_failed_checks or [])) or "None"
    )
    fu_str = (
        ", ".join(f"{name} ({cnt}x)" for name, cnt in (top_followup_alerts or [])) or "None"
    )
    unlisted_ops_str = (
        ", ".join(f"{name} ({cnt}x)" for name, cnt in (unlisted_operators or [])[:25]) or "None"
    )
    unlisted_provs_str = (
        ", ".join(f"{name} ({cnt}x)" for name, cnt in (unlisted_providers or [])[:15]) or "None"
    )

    digest_lines: list[str] = []
    for kc in cases[:60]:
        reas = kc.reasoning.strip().replace("\n", " ")[:180]
        conc = kc.conclusion.strip().replace("\n", " ")[:220]
        rev_bits: list[str] = []
        if kc.reviewer_result:
            rev_bits.append(f"Result={kc.reviewer_result}")
        if kc.first_failed_check:
            rev_bits.append(f"Failed={kc.first_failed_check}")
        if kc.reviewer_notes and kc.reviewer_notes.strip().upper() != "PASS":
            rev_bits.append(f"Notes={kc.reviewer_notes.strip()[:120]}")
        if kc.followup_check and kc.followup_check.strip().lower() != "ok":
            rev_bits.append(f"FUAlert={kc.followup_check.strip()[:90]}")
        rev_str = f" | REVIEW[{'; '.join(rev_bits)}]" if rev_bits else ""
        digest_lines.append(
            f"- Row {kc.excel_row_number} ({kc.case_type}/{kc.case_state}) Op={kc.operator_name or '?'} "
            f"Prov={kc.provider or '?'} Act={kc.actions_taken or '?'} Esc={kc.escalated_to or '-'}{rev_str}\n"
            f"  Summary: {kc.issue_summary.strip()[:140]}\n"
            f"  Reasoning: {reas}\n"
            f"  Reply: {conc}"
        )

    states_csv = ", ".join(CASE_STATES)
    actions_csv = ", ".join(ACTIONS_TAKEN_OPTIONS)
    where_csv = ", ".join(w for w in WHERE_ISSUE_SITS_OPTIONS if w)

    system_prompt = (
        "You are an L1/NOC iGaming Support Operations Architect analyzing historical Backlog Cases rows "
        "to continuously improve the team's support knowledge base (Scenarios, Runbook Tips, Learned QA Rules, and Operator/Provider lists).\n"
        "IMPORTANT: Do NOT call any tools, run commands, or read any files. Respond directly in one turn strictly matching the JSON schema.\n"
        "STRICT QUALITY & COMPLIANCE RULES:\n"
        "1. NEVER duplicate an existing scenario listed below. Only propose a new_scenario if a genuinely distinct recurring pattern appears in the cases (or leave new_scenarios empty).\n"
        "2. For any new_scenario or suggested_template_improvement:\n"
        "   - Write formal, concise English L1 support templates using bracketed placeholders like [Player ID], [Round ID], [Game], [Time UTC], [Amount].\n"
        "   - Use this exact compact opening and closing (no blank line inside opening or closing):\n"
        "     Hello Team!\n"
        "     Thank you for reaching out.\n\n"
        "     [body]\n\n"
        "     Please let us know if you need any further assistance!\n"
        "     Best regards.\n"
        "   - Keep default_reasoning VERY DIRECT (1 short sentence, max ~15-20 words, root cause or action only; never repeat the operator request).\n"
        "   - NEVER include specific real player/round IDs from the spreadsheet inside templates.\n"
        "   - STRICTLY NEVER leak 'Provider Request', 'Provider Response', 'Full Log', or 'Internal Player ID'.\n"
        "   - NEVER promise a fix timeframe, guaranteed resolution, or balance credit.\n"
        "   - NEVER imply player fraud.\n"
        "   - NEVER sign with a client operator name.\n"
        f"   - Use valid values: category in (Round, Launch, Fraud, Escalation, General), default_case_state in ({states_csv}), "
        f"default_actions_taken in ({actions_csv}), default_escalated_to STRICTLY ONLY in ('None', 'Provider', 'Internal Team (Alex / Genimir / Pedro)'), default_where_sits in ({where_csv}, '').\n"
        "3. For scenario_improvements, target_code MUST match an exact existing scenario code below. Leave unchanged subfields as \"\".\n"
        "4. For learned_rules, focus on concrete, preventative QA lessons grounded in reviewer failures ('Needs work', 'Fail', 'First failed check', 'Reviewer notes', 'Follow-up check'). Category must be one of: QA, Communication, Escalation, Workflow. Never duplicate Existing Learned Rules.\n"
        "5. For suggested_operators and suggested_providers, pick clean canonical spellings from Unlisted candidates (preferring frequent real operator/provider names, merging casing variants, avoiding N/A or ticket junk).\n"
        "6. Keep everything high-signal, concise, and practical — quality beats quantity.\n\n"
        f"Existing Scenarios ({len(scenarios)}):\n{scenario_lines}\n\n"
        f"Existing Learned Rules:\n{rules_lines}\n\n"
        f"Known Operators: {', '.join(operators[:40])}\n"
        f"Known Providers: {', '.join(providers[:30])}"
    )

    user_input = (
        f"Analysis Mode: {analysis_mode}\n"
        f"Cases Included in Batch: {len(digest_lines)}\n"
        f"Aggregate Top Failed Reviewer Checks: {failed_str}\n"
        f"Aggregate Follow-up Alerts: {fu_str}\n"
        f"Unlisted Operator Candidates (freq): {unlisted_ops_str}\n"
        f"Unlisted Provider Candidates (freq): {unlisted_provs_str}\n\n"
        "Spreadsheet Cases Digest:\n" + "\n".join(digest_lines)
    )

    return AIRequest(
        task="sheet_learning",
        user_input=user_input,
        system_prompt=system_prompt,
        json_schema=SHEET_LEARNING_SCHEMA,
    )
