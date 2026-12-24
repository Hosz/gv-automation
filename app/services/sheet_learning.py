"""Deterministic sheet knowledge indexing, few-shot retrieval, and AI feedback application."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.config import (
    ACTIONS_TAKEN_OPTIONS,
    CASE_STATES,
    WHERE_ISSUE_SITS_OPTIONS,
    normalize_escalated_to,
)
from app.db.database import Database
from app.db.models import AIFeedbackRun, CaseRecord, KnowledgeCase, LearnedRule, Scenario, SheetCaseRow
from app.services.guardrails import evaluate_case_guardrails
from app.services.sheet_sync import SheetSnapshot

_WORD_RE = re.compile(r"[a-z0-9]{3,}", re.IGNORECASE)
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "was", "were",
    "are", "not", "but", "can", "could", "will", "would", "please", "team", "hello",
    "thank", "thanks", "regards", "best", "kind", "dear", "check", "checked", "issue",
    "case", "ticket", "operator", "provider", "player", "round", "game", "games",
    "live", "closed", "open", "pending", "progress", "solved", "yes", "none", "null",
    "que", "com", "para", "por", "uma", "uns", "das", "dos", "nao", "não", "foi",
    "esta", "está", "como", "mais", "mas", "pelo", "pela", "sobre", "aqui", "ainda",
}
_IGNORED_LOOKUPS = {"", "n/a", "na", "-", "none", "unknown", "other", "multiple"}


@dataclass
class KnowledgeSyncSummary:
    total_indexed: int = 0
    new_or_changed: int = 0
    unanalyzed_count: int = 0


@dataclass
class SheetInsights:
    total_rows: int = 0
    unanalyzed_rows: int = 0
    live_rows: int = 0
    closed_rows: int = 0
    reviewer_counts: dict[str, int] = field(default_factory=dict)
    top_failed_checks: list[tuple[str, int]] = field(default_factory=list)
    top_followup_alerts: list[tuple[str, int]] = field(default_factory=list)
    unlisted_operators: list[tuple[str, int]] = field(default_factory=list)
    unlisted_providers: list[tuple[str, int]] = field(default_factory=list)
    casing_variants: list[tuple[str, list[str]]] = field(default_factory=list)


def compute_row_fingerprint(row: SheetCaseRow) -> str:
    """Stable SHA-256 digest representing the meaningful content of a spreadsheet row."""
    c = row.case
    parts = [
        c.shift_date.strip(),
        c.ticket_id.strip(),
        c.case_type.strip(),
        c.case_state.strip(),
        c.operator_name.strip(),
        c.provider.strip(),
        c.issue_summary.strip(),
        c.actions_taken.strip(),
        c.reasoning.strip(),
        c.conclusion.strip(),
        c.escalated_to.strip(),
        c.where_issue_sits.strip(),
        c.current_situation.strip(),
        row.reviewer_result.strip(),
        row.first_failed_check.strip(),
        row.reviewer_notes.strip(),
        row.followup_check.strip(),
    ]
    raw = "\x1f".join(parts).encode("utf-8", errors="replace")
    return hashlib.sha256(raw).hexdigest()[:24]


def sheet_row_to_knowledge_case(row: SheetCaseRow) -> KnowledgeCase:
    c = row.case
    return KnowledgeCase(
        fingerprint=compute_row_fingerprint(row),
        excel_row_number=row.excel_row_number,
        shift_date=c.shift_date,
        ticket_id=c.ticket_id,
        case_type=c.case_type,
        case_state=c.case_state,
        operator_name=c.operator_name,
        provider=c.provider,
        issue_summary=c.issue_summary,
        actions_taken=c.actions_taken,
        reasoning=c.reasoning,
        conclusion=c.conclusion,
        escalated_to=c.escalated_to,
        where_issue_sits=c.where_issue_sits,
        current_situation=c.current_situation,
        reviewer_result=row.reviewer_result,
        first_failed_check=row.first_failed_check,
        reviewer_notes=row.reviewer_notes,
        followup_check=row.followup_check,
    )


def sync_snapshot_to_knowledge_db(db: Database, snapshot: SheetSnapshot) -> KnowledgeSyncSummary:
    """Index all rows from a SheetSnapshot into SQLite while tracking incremental deltas."""
    if not snapshot.rows or snapshot.error:
        return KnowledgeSyncSummary(
            total_indexed=db.count_knowledge_cases(),
            new_or_changed=0,
            unanalyzed_count=db.count_knowledge_cases(only_unanalyzed=True),
        )
    items = [sheet_row_to_knowledge_case(r) for r in snapshot.rows]
    # Full spreadsheet sync (local file or Excel Online Graph) replaces edited/stale fingerprints; clipboard sync is additive
    replace_missing = snapshot.source_path is not None or snapshot.is_remote
    total, new_or_changed = db.sync_knowledge_cases(items, replace_missing=replace_missing)
    unanalyzed = db.count_knowledge_cases(only_unanalyzed=True)
    return KnowledgeSyncSummary(
        total_indexed=total,
        new_or_changed=new_or_changed,
        unanalyzed_count=unanalyzed,
    )


def _compact_key(text: str) -> str:
    """Alphanumeric-only lowercase key to catch spacing/punctuation duplicates (e.g. NovaCode vs Nova Code)."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def compute_sheet_insights(db: Database) -> SheetInsights:
    """Compute instant zero-AI analytics, reviewer patterns, and unlisted lookups from SQLite."""
    rows = db.list_knowledge_cases()
    existing_ops_compact = {_compact_key(o) for o in db.list_lookup_items("operator")}
    existing_provs_compact = {_compact_key(p) for p in db.list_lookup_items("provider")}

    reviewer_counts: Counter[str] = Counter()
    failed_checks: Counter[str] = Counter()
    fu_alerts: Counter[str] = Counter()
    op_variants: dict[str, Counter[str]] = defaultdict(Counter)
    prov_variants: dict[str, Counter[str]] = defaultdict(Counter)

    live_cnt = 0
    closed_cnt = 0
    unanalyzed_cnt = 0

    for kc in rows:
        if not kc.analyzed_by_ai:
            unanalyzed_cnt += 1
        if kc.case_type == "Live":
            live_cnt += 1
        if kc.case_state == "Closed":
            closed_cnt += 1

        res = kc.reviewer_result.strip()
        if res:
            reviewer_counts[res] += 1
        fc = kc.first_failed_check.strip()
        if fc:
            failed_checks[fc] += 1
        fu = kc.followup_check.strip()
        if fu and fu.lower() != "ok":
            fu_alerts[fu] += 1

        op = kc.operator_name.strip()
        op_ck = _compact_key(op)
        if op and op.lower() not in _IGNORED_LOOKUPS and op_ck:
            op_variants[op_ck][op] += 1

        pr = kc.provider.strip()
        pr_ck = _compact_key(pr)
        if pr and pr.lower() not in _IGNORED_LOOKUPS and pr_ck:
            prov_variants[pr_ck][pr] += 1

    unlisted_ops: list[tuple[str, int]] = []
    casing_variants: list[tuple[str, list[str]]] = []
    for key, counts in op_variants.items():
        canonical, _ = counts.most_common(1)[0]
        total_occ = sum(counts.values())
        if len(counts) > 1:
            variants_str = [f"{name} ({cnt}x)" for name, cnt in counts.most_common()]
            casing_variants.append((canonical, variants_str))
        if key not in existing_ops_compact:
            unlisted_ops.append((canonical, total_occ))

    unlisted_provs: list[tuple[str, int]] = []
    for key, counts in prov_variants.items():
        canonical, _ = counts.most_common(1)[0]
        total_occ = sum(counts.values())
        if key not in existing_provs_compact:
            unlisted_provs.append((canonical, total_occ))

    unlisted_ops.sort(key=lambda x: (-x[1], x[0].lower()))
    unlisted_provs.sort(key=lambda x: (-x[1], x[0].lower()))
    casing_variants.sort(key=lambda x: x[0].lower())

    return SheetInsights(
        total_rows=len(rows),
        unanalyzed_rows=unanalyzed_cnt,
        live_rows=live_cnt,
        closed_rows=closed_cnt,
        reviewer_counts=dict(reviewer_counts),
        top_failed_checks=failed_checks.most_common(8),
        top_followup_alerts=fu_alerts.most_common(6),
        unlisted_operators=unlisted_ops,
        unlisted_providers=unlisted_provs,
        casing_variants=casing_variants,
    )


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in _WORD_RE.findall((text or "").lower())
        if tok not in _STOPWORDS and not tok.isdigit()
    }


def find_similar_knowledge_cases(
    db: Database,
    query_text: str,
    *,
    limit: int = 3,
) -> list[KnowledgeCase]:
    """Retrieve the top approved historical cases most relevant to the current ticket text."""
    q_tokens = _tokenize(query_text)
    if not q_tokens:
        return []
    q_lower = (query_text or "").lower()

    candidates = db.list_knowledge_cases()
    scored: list[tuple[float, KnowledgeCase]] = []

    for kc in candidates:
        # Never teach AI Auto-Fill from cases explicitly failed by a reviewer
        rev = kc.reviewer_result.strip().lower()
        if rev == "fail":
            continue
        if not (kc.issue_summary.strip() or kc.reasoning.strip() or kc.conclusion.strip()):
            continue

        score = 0.0
        op_low = kc.operator_name.strip().lower()
        if op_low and len(op_low) >= 3 and op_low in q_lower:
            score += 3.5

        prov_low = kc.provider.strip().lower()
        if prov_low and len(prov_low) >= 3 and prov_low in q_lower:
            score += 3.0

        sum_overlap = len(q_tokens & _tokenize(kc.issue_summary))
        reas_overlap = len(q_tokens & _tokenize(kc.reasoning))
        conc_overlap = len(q_tokens & _tokenize(kc.conclusion))
        act_overlap = len(q_tokens & _tokenize(kc.actions_taken))

        score += sum_overlap * 2.5 + reas_overlap * 1.8 + conc_overlap * 0.9 + act_overlap * 1.0
        if score <= 1.5:
            continue

        # Quality bonuses
        if rev == "pass":
            score += 2.0
        elif rev == "needs work":
            score -= 1.2
        if kc.case_state == "Closed":
            score += 0.8
        if kc.case_type == "Live":
            score += 0.6

        scored.append((score, kc))

    scored.sort(key=lambda pair: (-pair[0], -pair[1].excel_row_number))
    return [kc for _, kc in scored[:limit]]


def select_rows_for_learning(
    db: Database,
    mode: str = "delta",
    *,
    max_cases: int = 60,
) -> list[KnowledgeCase]:
    """Select a high-signal balanced batch of spreadsheet rows for AI learning.

    Modes:
    - 'delta': Only newly synced/changed rows not yet analyzed (falls back to 'recent' if none).
    - 'recent': Most recent rows across the whole sheet (balancing Live/Closed + reviewer rows).
    - 'reviewer': Rows with reviewer feedback (Needs work / Fail / notes) or follow-up alerts.
    """
    if mode == "delta":
        pool = db.list_knowledge_cases(only_unanalyzed=True)
        if not pool:
            pool = db.list_knowledge_cases(only_unanalyzed=False)
    elif mode == "reviewer":
        all_rows = db.list_knowledge_cases(only_unanalyzed=False)
        pool = [
            r
            for r in all_rows
            if r.reviewer_result.strip().lower() in ("needs work", "fail")
            or bool(r.first_failed_check.strip())
            or (r.reviewer_notes.strip() and r.reviewer_notes.strip().upper() != "PASS")
            or (r.followup_check.strip() and r.followup_check.strip().lower() != "ok")
        ]
    else:
        pool = db.list_knowledge_cases(only_unanalyzed=False)

    if len(pool) <= max_cases:
        return pool

    # Partition so the AI sees human-graded reviewer failures, follow-up alerts, AND clean Live/Closed patterns
    graded_reviewer_rows = [
        r
        for r in pool
        if r.reviewer_result.strip().lower() in ("needs work", "fail")
        or bool(r.first_failed_check.strip())
        or (r.reviewer_notes.strip() and r.reviewer_notes.strip().upper() != "PASS")
    ]
    graded_fps = {r.fingerprint for r in graded_reviewer_rows}
    followup_alert_rows = [
        r
        for r in pool
        if r.fingerprint not in graded_fps
        and bool(r.followup_check.strip())
        and r.followup_check.strip().lower() != "ok"
    ]
    flagged_fps = graded_fps | {r.fingerprint for r in followup_alert_rows}
    passed_or_live = [
        r
        for r in pool
        if r.fingerprint not in flagged_fps
        and (r.case_type == "Live" or r.reviewer_result.strip().lower() == "pass")
    ]
    used_fps = flagged_fps | {r.fingerprint for r in passed_or_live}
    others = [r for r in pool if r.fingerprint not in used_fps]

    rev_quota = min(len(graded_reviewer_rows), max(14, max_cases // 4))
    selected: list[KnowledgeCase] = graded_reviewer_rows[:rev_quota]

    fu_quota = min(len(followup_alert_rows), max(5, max_cases // 10))
    selected.extend(followup_alert_rows[:fu_quota])

    remaining = max_cases - len(selected)
    live_quota = min(len(passed_or_live), remaining)
    selected.extend(passed_or_live[:live_quota])

    remaining = max_cases - len(selected)
    if remaining > 0:
        selected.extend(others[:remaining])

    return selected


def validate_suggested_scenario(item: dict[str, Any]) -> list[str]:
    """Run deterministic QA safety checks on an AI-suggested scenario before approval."""
    warnings: list[str] = []
    title = str(item.get("title", "") or "").strip()
    tpl = str(item.get("response_template", "") or "").strip()
    if not title:
        warnings.append("Missing scenario title.")
    if not tpl:
        warnings.append("Response template is empty.")

    sample = CaseRecord(
        ticket_id="SAMPLE-1",
        operator_name="SampleOp",
        case_type="Live",
        case_state=str(item.get("default_case_state", "Closed") or "Closed"),
        issue_summary=str(item.get("default_issue_summary", "") or title),
        actions_taken=str(item.get("default_actions_taken", "Solved by me") or "Solved by me"),
        reasoning=str(item.get("default_reasoning", "") or ""),
        conclusion=tpl,
        escalated_to=normalize_escalated_to(str(item.get("default_escalated_to", "") or "")),
        money_involved="Yes" if item.get("is_money_related") else "",
    )
    alerts = evaluate_case_guardrails(sample)
    for a in alerts:
        # Placeholders are expected inside scenario templates; only flag compliance hazards
        if a.code in ("PROVIDER_DATA_LEAK", "UNCONFIRMED_PROMISE", "FRAUD_IMPLIED", "MONEY_NOT_ESCALATED"):
            warnings.append(a.message)
    return warnings


def _unique_scenario_code(db: Database, raw_code: str) -> str:
    base = re.sub(r"[^A-Z0-9-]", "", (raw_code or "").upper().replace("_", "-").replace(" ", "-"))
    if not base or len(base) < 3:
        base = "LEARNED-SCENARIO"
    candidate = base[:24]
    suffix = 2
    while db.get_scenario_by_code(candidate) is not None:
        candidate = f"{base[:20]}-{suffix}"
        suffix += 1
    return candidate


def apply_learning_selections(
    db: Database,
    *,
    source_label: str,
    rows_analyzed: int,
    analyzed_fingerprints: list[str],
    mark_analyzed: bool,
    summary: str,
    new_scenarios: list[dict[str, Any]],
    scenario_improvements: list[dict[str, Any]],
    learned_rules: list[dict[str, Any]],
    operators: list[str],
    providers: list[str],
) -> AIFeedbackRun:
    """Persist all human-approved AI learning suggestions permanently into SQLite."""
    new_sc_cnt = 0
    upd_sc_cnt = 0
    rule_cnt = 0
    lookup_cnt = 0

    existing_scenarios = db.list_scenarios()
    max_sort = max((s.sort_order for s in existing_scenarios), default=200)

    for item in new_scenarios:
        title = str(item.get("title", "") or "").strip()
        if not title:
            continue
        cat = str(item.get("category", "General") or "General").strip()
        if cat not in ("Round", "Launch", "Fraud", "Escalation", "General"):
            cat = "General"
        state = str(item.get("default_case_state", "Closed") or "Closed").strip()
        if state not in CASE_STATES:
            state = "Closed"
        actions = str(item.get("default_actions_taken", "Solved by me") or "Solved by me").strip()
        if actions not in ACTIONS_TAKEN_OPTIONS:
            actions = "Solved by me"
        where_sits = str(item.get("default_where_sits", "") or "").strip()
        if where_sits not in WHERE_ISSUE_SITS_OPTIONS:
            where_sits = ""

        max_sort += 10
        sc = Scenario(
            id=None,
            code=_unique_scenario_code(db, str(item.get("code", "") or "")),
            title=title,
            category=cat,
            starred=False,
            default_case_state=state,
            default_actions_taken=actions,
            default_escalated_to=normalize_escalated_to(str(item.get("default_escalated_to", "") or "")),
            default_issue_summary=str(item.get("default_issue_summary", "") or title).strip(),
            default_reasoning=str(item.get("default_reasoning", "") or "").strip(),
            response_template=str(item.get("response_template", "") or "").strip(),
            runbook_tip=str(item.get("runbook_tip", "") or "").strip(),
            default_where_sits=where_sits,
            default_provider=str(item.get("default_provider", "") or "").strip(),
            default_stage="Resolved" if state == "Closed" else "Provider",
            is_money_related=bool(item.get("is_money_related", False)),
            sort_order=max_sort,
        )
        db.save_scenario(sc)
        new_sc_cnt += 1

    for imp in scenario_improvements:
        code = str(imp.get("target_code", "") or "").strip()
        if not code:
            continue
        existing = db.get_scenario_by_code(code)
        if existing is None:
            continue
        changed = False
        tip = str(imp.get("suggested_runbook_tip", "") or "").strip()
        if tip:
            existing.runbook_tip = tip
            changed = True
        reas = str(imp.get("suggested_reasoning_improvement", "") or "").strip()
        if reas:
            existing.default_reasoning = reas
            changed = True
        tpl = str(imp.get("suggested_template_improvement", "") or "").strip()
        if tpl:
            existing.response_template = tpl
            changed = True
        if changed:
            db.save_scenario(existing)
            upd_sc_cnt += 1

    for r in learned_rules:
        title = str(r.get("title", "") or "").strip()
        text = str(r.get("rule_text", "") or "").strip()
        if not title or not text:
            continue
        cat = str(r.get("category", "QA") or "QA").strip()
        if cat not in ("QA", "Communication", "Escalation", "Workflow"):
            cat = "QA"
        db.save_learned_rule(
            LearnedRule(
                title=title,
                category=cat,
                rule_text=text,
                source_summary=str(r.get("source_summary", "") or "").strip(),
                active=True,
            )
        )
        rule_cnt += 1

    existing_ops_low = {o.lower() for o in db.list_lookup_items("operator")}
    for op in operators:
        cleaned = (op or "").strip()
        if cleaned and cleaned.lower() not in _IGNORED_LOOKUPS and cleaned.lower() not in existing_ops_low:
            db.add_lookup_item("operator", cleaned)
            existing_ops_low.add(cleaned.lower())
            lookup_cnt += 1

    existing_provs_low = {p.lower() for p in db.list_lookup_items("provider")}
    for pr in providers:
        cleaned = (pr or "").strip()
        if cleaned and cleaned.lower() not in _IGNORED_LOOKUPS and cleaned.lower() not in existing_provs_low:
            db.add_lookup_item("provider", cleaned)
            existing_provs_low.add(cleaned.lower())
            lookup_cnt += 1

    if mark_analyzed and analyzed_fingerprints:
        db.mark_knowledge_analyzed(analyzed_fingerprints)

    return db.record_feedback_run(
        AIFeedbackRun(
            source_label=source_label,
            rows_analyzed=rows_analyzed,
            summary=summary.strip(),
            new_scenarios_applied=new_sc_cnt,
            updated_scenarios_applied=upd_sc_cnt,
            lookups_applied=lookup_cnt,
            rules_applied=rule_cnt,
        )
    )
