"""SQLite persistence layer for scenarios, shift cases, lookup lists, and settings."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import (
    DB_PATH,
    DEFAULT_OPERATORS,
    DEFAULT_PROVIDERS,
    DEFAULT_WATCH_DIR,
    normalize_escalated_to,
)
from app.db.models import (
    AIFeedbackRun,
    AppSettings,
    CaseRecord,
    KnowledgeCase,
    LearnedRule,
    Scenario,
)


class Database:
    """Lightweight SQLite repository with automatic schema creation and seeding."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS scenarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                starred INTEGER NOT NULL DEFAULT 0,
                default_case_state TEXT NOT NULL DEFAULT 'Closed',
                default_actions_taken TEXT NOT NULL DEFAULT 'Solved by me',
                default_escalated_to TEXT NOT NULL DEFAULT '',
                default_issue_summary TEXT NOT NULL DEFAULT '',
                default_reasoning TEXT NOT NULL DEFAULT '',
                response_template TEXT NOT NULL DEFAULT '',
                runbook_tip TEXT NOT NULL DEFAULT '',
                default_where_sits TEXT NOT NULL DEFAULT '',
                default_provider TEXT NOT NULL DEFAULT '',
                default_stage TEXT NOT NULL DEFAULT 'Resolved',
                default_why_unresolved TEXT NOT NULL DEFAULT '',
                default_next_action TEXT NOT NULL DEFAULT '',
                default_priority TEXT NOT NULL DEFAULT 'Normal',
                is_money_related INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scenario_code TEXT NOT NULL DEFAULT '',
                shift_date TEXT NOT NULL DEFAULT '',
                case_date TEXT NOT NULL DEFAULT '',
                shift TEXT NOT NULL DEFAULT '19:00-03:00',
                team_member TEXT NOT NULL DEFAULT '',
                ticket_id TEXT NOT NULL DEFAULT '',
                case_type TEXT NOT NULL DEFAULT 'Live',
                case_state TEXT NOT NULL DEFAULT 'Closed',
                operator_name TEXT NOT NULL DEFAULT '',
                issue_summary TEXT NOT NULL DEFAULT '',
                actions_taken TEXT NOT NULL DEFAULT '',
                reasoning TEXT NOT NULL DEFAULT '',
                conclusion TEXT NOT NULL DEFAULT '',
                escalated_to TEXT NOT NULL DEFAULT '',
                recorded TEXT NOT NULL DEFAULT 'Yes',
                current_situation TEXT NOT NULL DEFAULT '',
                estimated_resolution_time TEXT NOT NULL DEFAULT '',
                operator_msg_time TEXT NOT NULL DEFAULT '',
                action_time TEXT NOT NULL DEFAULT '',
                situation_stage TEXT NOT NULL DEFAULT 'Resolved',
                provider TEXT NOT NULL DEFAULT '',
                session_or_round_id_included TEXT NOT NULL DEFAULT '',
                time_in_utc_included TEXT NOT NULL DEFAULT '',
                error_text_included TEXT NOT NULL DEFAULT '',
                operators_affected TEXT NOT NULL DEFAULT '',
                scope_checked TEXT NOT NULL DEFAULT '',
                where_issue_sits TEXT NOT NULL DEFAULT '',
                money_involved TEXT NOT NULL DEFAULT '',
                amount_eur TEXT NOT NULL DEFAULT '',
                known_outcome TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Low',
                escalate_now TEXT NOT NULL DEFAULT 'No',
                why_unresolved TEXT NOT NULL DEFAULT '',
                next_action TEXT NOT NULL DEFAULT '',
                follow_up_customer TEXT NOT NULL DEFAULT 'No',
                next_update_due TEXT NOT NULL DEFAULT '',
                owner_next_step TEXT NOT NULL DEFAULT 'Next shift',
                last_updated TEXT NOT NULL DEFAULT '',
                player_id TEXT NOT NULL DEFAULT '',
                round_id TEXT NOT NULL DEFAULT '',
                game_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS lookup_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(kind, name)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sheet_knowledge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fingerprint TEXT UNIQUE NOT NULL,
                excel_row_number INTEGER NOT NULL DEFAULT 0,
                shift_date TEXT NOT NULL DEFAULT '',
                ticket_id TEXT NOT NULL DEFAULT '',
                case_type TEXT NOT NULL DEFAULT 'Live',
                case_state TEXT NOT NULL DEFAULT 'Closed',
                operator_name TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT '',
                issue_summary TEXT NOT NULL DEFAULT '',
                actions_taken TEXT NOT NULL DEFAULT '',
                reasoning TEXT NOT NULL DEFAULT '',
                conclusion TEXT NOT NULL DEFAULT '',
                escalated_to TEXT NOT NULL DEFAULT '',
                where_issue_sits TEXT NOT NULL DEFAULT '',
                current_situation TEXT NOT NULL DEFAULT '',
                reviewer_result TEXT NOT NULL DEFAULT '',
                first_failed_check TEXT NOT NULL DEFAULT '',
                reviewer_notes TEXT NOT NULL DEFAULT '',
                followup_check TEXT NOT NULL DEFAULT '',
                analyzed_by_ai INTEGER NOT NULL DEFAULT 0,
                synced_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS learned_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'QA',
                rule_text TEXT NOT NULL,
                source_summary TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_feedback_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ran_at TEXT NOT NULL,
                source_label TEXT NOT NULL DEFAULT '',
                rows_analyzed INTEGER NOT NULL DEFAULT 0,
                summary TEXT NOT NULL DEFAULT '',
                new_scenarios_applied INTEGER NOT NULL DEFAULT 0,
                updated_scenarios_applied INTEGER NOT NULL DEFAULT 0,
                lookups_applied INTEGER NOT NULL DEFAULT 0,
                rules_applied INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        self.conn.commit()

    def seed_if_empty(self, scenarios: list[Scenario]) -> None:
        """Populate initial scenarios, operators, and providers only on first run."""
        cur = self.conn.execute("SELECT COUNT(*) AS cnt FROM scenarios")
        if cur.fetchone()["cnt"] == 0:
            for idx, sc in enumerate(scenarios):
                if not sc.sort_order:
                    sc.sort_order = (idx + 1) * 10
                self.save_scenario(sc)

        cur_ops = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM lookup_items WHERE kind = 'operator'"
        )
        if cur_ops.fetchone()["cnt"] == 0:
            for op in DEFAULT_OPERATORS:
                self.add_lookup_item("operator", op)

        cur_prov = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM lookup_items WHERE kind = 'provider'"
        )
        if cur_prov.fetchone()["cnt"] == 0:
            for prov in DEFAULT_PROVIDERS:
                self.add_lookup_item("provider", prov)

    # ── Scenarios ──────────────────────────────────────────────────────────

    def _row_to_scenario(self, row: sqlite3.Row) -> Scenario:
        return Scenario(
            id=row["id"],
            code=row["code"],
            title=row["title"],
            category=row["category"],
            starred=bool(row["starred"]),
            default_case_state=row["default_case_state"],
            default_actions_taken=row["default_actions_taken"],
            default_escalated_to=row["default_escalated_to"],
            default_issue_summary=row["default_issue_summary"],
            default_reasoning=row["default_reasoning"],
            response_template=row["response_template"],
            runbook_tip=row["runbook_tip"],
            default_where_sits=row["default_where_sits"],
            default_provider=row["default_provider"],
            default_stage=row["default_stage"],
            default_why_unresolved=row["default_why_unresolved"],
            default_next_action=row["default_next_action"],
            default_priority=row["default_priority"],
            is_money_related=bool(row["is_money_related"]),
            sort_order=row["sort_order"],
        )

    def list_scenarios(self) -> list[Scenario]:
        rows = self.conn.execute(
            "SELECT * FROM scenarios ORDER BY starred DESC, sort_order ASC, title ASC"
        ).fetchall()
        return [self._row_to_scenario(r) for r in rows]

    def get_scenario_by_code(self, code: str) -> Scenario | None:
        row = self.conn.execute(
            "SELECT * FROM scenarios WHERE code = ?", (code,)
        ).fetchone()
        return self._row_to_scenario(row) if row else None

    def save_scenario(self, sc: Scenario) -> Scenario:
        if not sc.code.strip():
            sc.code = f"CUSTOM-{int(datetime.now().timestamp())}"
        sc.default_escalated_to = normalize_escalated_to(sc.default_escalated_to)
        if sc.id is None:
            cur = self.conn.execute(
                """
                INSERT INTO scenarios (
                    code, title, category, starred, default_case_state,
                    default_actions_taken, default_escalated_to, default_issue_summary,
                    default_reasoning, response_template, runbook_tip,
                    default_where_sits, default_provider, default_stage,
                    default_why_unresolved, default_next_action, default_priority,
                    is_money_related, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sc.code,
                    sc.title,
                    sc.category,
                    int(sc.starred),
                    sc.default_case_state,
                    sc.default_actions_taken,
                    sc.default_escalated_to,
                    sc.default_issue_summary,
                    sc.default_reasoning,
                    sc.response_template,
                    sc.runbook_tip,
                    sc.default_where_sits,
                    sc.default_provider,
                    sc.default_stage,
                    sc.default_why_unresolved,
                    sc.default_next_action,
                    sc.default_priority,
                    int(sc.is_money_related),
                    sc.sort_order,
                ),
            )
            sc.id = cur.lastrowid
        else:
            self.conn.execute(
                """
                UPDATE scenarios SET
                    code = ?, title = ?, category = ?, starred = ?,
                    default_case_state = ?, default_actions_taken = ?,
                    default_escalated_to = ?, default_issue_summary = ?,
                    default_reasoning = ?, response_template = ?,
                    runbook_tip = ?, default_where_sits = ?,
                    default_provider = ?, default_stage = ?,
                    default_why_unresolved = ?, default_next_action = ?,
                    default_priority = ?, is_money_related = ?, sort_order = ?
                WHERE id = ?
                """,
                (
                    sc.code,
                    sc.title,
                    sc.category,
                    int(sc.starred),
                    sc.default_case_state,
                    sc.default_actions_taken,
                    sc.default_escalated_to,
                    sc.default_issue_summary,
                    sc.default_reasoning,
                    sc.response_template,
                    sc.runbook_tip,
                    sc.default_where_sits,
                    sc.default_provider,
                    sc.default_stage,
                    sc.default_why_unresolved,
                    sc.default_next_action,
                    sc.default_priority,
                    int(sc.is_money_related),
                    sc.sort_order,
                    sc.id,
                ),
            )
        self.conn.commit()
        return sc

    def toggle_scenario_star(self, scenario_id: int, starred: bool) -> None:
        self.conn.execute(
            "UPDATE scenarios SET starred = ? WHERE id = ?", (int(starred), scenario_id)
        )
        self.conn.commit()

    def delete_scenario(self, scenario_id: int) -> None:
        self.conn.execute("DELETE FROM scenarios WHERE id = ?", (scenario_id,))
        self.conn.commit()

    def export_scenarios_json(self) -> str:
        payload = {
            "version": 1,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "scenarios": [s.to_dict() for s in self.list_scenarios()],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    def import_scenarios_json(self, raw_json: str) -> int:
        data = json.loads(raw_json)
        items = data.get("scenarios", data if isinstance(data, list) else [])
        imported = 0
        for item in items:
            sc = Scenario.from_dict(item)
            existing = self.get_scenario_by_code(sc.code) if sc.code else None
            if existing:
                sc.id = existing.id
            else:
                sc.id = None
            self.save_scenario(sc)
            imported += 1
        return imported

    # ── Cases ──────────────────────────────────────────────────────────────

    def _row_to_case(self, row: sqlite3.Row) -> CaseRecord:
        return CaseRecord(
            id=row["id"],
            scenario_code=row["scenario_code"],
            shift_date=row["shift_date"],
            case_date=row["case_date"],
            shift=row["shift"],
            team_member=row["team_member"],
            ticket_id=row["ticket_id"],
            case_type=row["case_type"],
            case_state=row["case_state"],
            operator_name=row["operator_name"],
            issue_summary=row["issue_summary"],
            actions_taken=row["actions_taken"],
            reasoning=row["reasoning"],
            conclusion=row["conclusion"],
            escalated_to=row["escalated_to"],
            recorded=row["recorded"],
            current_situation=row["current_situation"],
            estimated_resolution_time=row["estimated_resolution_time"],
            operator_msg_time=row["operator_msg_time"],
            action_time=row["action_time"],
            situation_stage=row["situation_stage"],
            provider=row["provider"],
            session_or_round_id_included=row["session_or_round_id_included"],
            time_in_utc_included=row["time_in_utc_included"],
            error_text_included=row["error_text_included"],
            operators_affected=row["operators_affected"],
            scope_checked=row["scope_checked"],
            where_issue_sits=row["where_issue_sits"],
            money_involved=row["money_involved"],
            amount_eur=row["amount_eur"],
            known_outcome=row["known_outcome"],
            priority=row["priority"],
            escalate_now=row["escalate_now"],
            why_unresolved=row["why_unresolved"],
            next_action=row["next_action"],
            follow_up_customer=row["follow_up_customer"],
            next_update_due=row["next_update_due"],
            owner_next_step=row["owner_next_step"],
            last_updated=row["last_updated"],
            player_id=row["player_id"],
            round_id=row["round_id"],
            game_name=row["game_name"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def save_case(self, case: CaseRecord) -> CaseRecord:
        now = datetime.now().isoformat(timespec="seconds")
        case.updated_at = now
        case.escalated_to = normalize_escalated_to(case.escalated_to)
        if case.operator_name.strip():
            self.add_lookup_item("operator", case.operator_name.strip())
        if case.provider.strip():
            self.add_lookup_item("provider", case.provider.strip())

        params = (
            case.scenario_code,
            case.shift_date,
            case.case_date,
            case.shift,
            case.team_member,
            case.ticket_id,
            case.case_type,
            case.case_state,
            case.operator_name,
            case.issue_summary,
            case.actions_taken,
            case.reasoning,
            case.conclusion,
            case.escalated_to,
            case.recorded,
            case.current_situation,
            case.estimated_resolution_time,
            case.operator_msg_time,
            case.action_time,
            case.situation_stage,
            case.provider,
            case.session_or_round_id_included,
            case.time_in_utc_included,
            case.error_text_included,
            case.operators_affected,
            case.scope_checked,
            case.where_issue_sits,
            case.money_involved,
            case.amount_eur,
            case.known_outcome,
            case.priority,
            case.escalate_now,
            case.why_unresolved,
            case.next_action,
            case.follow_up_customer,
            case.next_update_due,
            case.owner_next_step,
            case.last_updated,
            case.player_id,
            case.round_id,
            case.game_name,
        )

        if case.id is None:
            case.created_at = now
            cur = self.conn.execute(
                """
                INSERT INTO cases (
                    scenario_code, shift_date, case_date, shift, team_member,
                    ticket_id, case_type, case_state, operator_name, issue_summary,
                    actions_taken, reasoning, conclusion, escalated_to, recorded,
                    current_situation, estimated_resolution_time,
                    operator_msg_time, action_time, situation_stage,
                    provider, session_or_round_id_included, time_in_utc_included,
                    error_text_included, operators_affected, scope_checked,
                    where_issue_sits, money_involved, amount_eur, known_outcome,
                    priority, escalate_now, why_unresolved, next_action,
                    follow_up_customer, next_update_due, owner_next_step, last_updated,
                    player_id, round_id, game_name, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?
                )
                """,
                params + (case.created_at, case.updated_at),
            )
            case.id = cur.lastrowid
        else:
            self.conn.execute(
                """
                UPDATE cases SET
                    scenario_code=?, shift_date=?, case_date=?, shift=?, team_member=?,
                    ticket_id=?, case_type=?, case_state=?, operator_name=?, issue_summary=?,
                    actions_taken=?, reasoning=?, conclusion=?, escalated_to=?, recorded=?,
                    current_situation=?, estimated_resolution_time=?,
                    operator_msg_time=?, action_time=?, situation_stage=?,
                    provider=?, session_or_round_id_included=?, time_in_utc_included=?,
                    error_text_included=?, operators_affected=?, scope_checked=?,
                    where_issue_sits=?, money_involved=?, amount_eur=?, known_outcome=?,
                    priority=?, escalate_now=?, why_unresolved=?, next_action=?,
                    follow_up_customer=?, next_update_due=?, owner_next_step=?, last_updated=?,
                    player_id=?, round_id=?, game_name=?, updated_at=?
                WHERE id = ?
                """,
                params + (case.updated_at, case.id),
            )
        self.conn.commit()
        return case

    def list_cases(self, shift_date: str | None = None, only_open: bool = False) -> list[CaseRecord]:
        clauses: list[str] = []
        args: list[str] = []
        if shift_date:
            clauses.append("shift_date = ?")
            args.append(shift_date)
        if only_open:
            clauses.append("case_state IN ('Open', 'In Progress', 'Pending')")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT * FROM cases {where} ORDER BY id DESC", args
        ).fetchall()
        return [self._row_to_case(r) for r in rows]

    def get_case(self, case_id: int) -> CaseRecord | None:
        row = self.conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        return self._row_to_case(row) if row else None

    def delete_case(self, case_id: int) -> None:
        self.conn.execute("DELETE FROM cases WHERE id = ?", (case_id,))
        self.conn.commit()

    def count_open_cases(self) -> int:
        cur = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM cases WHERE case_type = 'Live' AND case_state IN ('Open', 'In Progress', 'Pending')"
        )
        return int(cur.fetchone()["cnt"])

    # ── Lookups (Operators & Providers) ────────────────────────────────────

    def list_lookup_items(self, kind: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT name FROM lookup_items WHERE kind = ? ORDER BY LOWER(name) ASC",
            (kind,),
        ).fetchall()
        return [r["name"] for r in rows]

    def add_lookup_item(self, kind: str, name: str) -> None:
        cleaned = name.strip()
        if not cleaned:
            return
        self.conn.execute(
            "INSERT OR IGNORE INTO lookup_items (kind, name) VALUES (?, ?)",
            (kind, cleaned),
        )
        self.conn.commit()

    def delete_lookup_item(self, kind: str, name: str) -> None:
        self.conn.execute(
            "DELETE FROM lookup_items WHERE kind = ? AND name = ?", (kind, name)
        )
        self.conn.commit()

    # ── Settings ───────────────────────────────────────────────────────────

    def load_settings(self) -> AppSettings:
        rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {r["key"]: r["value"] for r in rows}
        default_cli = "agy --model gemini-4-hydrogen-low"
        stored_cli = raw.get("ai_cli_command", default_cli)
        upgraded_cli = False
        # Seamless upgrade for earlier DBs seeded with "gemini" when only `agy` is installed
        if stored_cli == "gemini" and shutil.which("gemini") is None and shutil.which("agy") is not None:
            stored_cli = default_cli
            upgraded_cli = True
        settings = AppSettings(
            team_member=raw.get("team_member", "Murilo Santos"),
            default_shift=raw.get("default_shift", "19:00-03:00"),
            theme=raw.get("theme", "dark"),
            clipboard_mode=raw.get("clipboard_mode", "tsv_only"),
            include_optional_on_copy=raw.get("include_optional_on_copy", "0") == "1",
            sheet_watch_dir=raw.get("sheet_watch_dir", str(DEFAULT_WATCH_DIR)),
            ai_enabled=raw.get("ai_enabled", "1") == "1",
            ai_mode=raw.get("ai_mode", "cli"),
            ai_cli_command=stored_cli,
            ai_api_endpoint=raw.get("ai_api_endpoint", ""),
            ai_api_model=raw.get("ai_api_model", ""),
            ai_use_sheet_memory=raw.get("ai_use_sheet_memory", "1") == "1",
            ai_notify_sheet_learning=raw.get("ai_notify_sheet_learning", "1") == "1",
            excel_client_id=raw.get("excel_client_id", ""),
            excel_tenant_id=raw.get("excel_tenant_id", "common") or "common",
            excel_share_url=raw.get("excel_share_url", ""),
            excel_sheet_name=raw.get("excel_sheet_name", ""),
            excel_poll_enabled=raw.get("excel_poll_enabled", "1") == "1",
            excel_poll_interval_sec=max(10, int(raw.get("excel_poll_interval_sec", "30") or "30")),
            excel_account_email=raw.get("excel_account_email", ""),
            auto_check_updates=raw.get("auto_check_updates", "1") == "1",
            skipped_update_version=raw.get("skipped_update_version", ""),
        )
        if upgraded_cli:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES ('ai_cli_command', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (stored_cli,),
            )
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES ('ai_enabled', '1') "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            )
            self.conn.commit()
            settings.ai_enabled = True
        return settings

    def save_settings(self, s: AppSettings) -> None:
        pairs = {
            "team_member": s.team_member,
            "default_shift": s.default_shift,
            "theme": s.theme,
            "clipboard_mode": s.clipboard_mode,
            "include_optional_on_copy": "1" if s.include_optional_on_copy else "0",
            "sheet_watch_dir": s.sheet_watch_dir or str(DEFAULT_WATCH_DIR),
            "ai_enabled": "1" if s.ai_enabled else "0",
            "ai_mode": s.ai_mode,
            "ai_cli_command": s.ai_cli_command,
            "ai_api_endpoint": s.ai_api_endpoint,
            "ai_api_model": s.ai_api_model,
            "ai_use_sheet_memory": "1" if s.ai_use_sheet_memory else "0",
            "ai_notify_sheet_learning": "1" if s.ai_notify_sheet_learning else "0",
            "excel_client_id": s.excel_client_id.strip(),
            "excel_tenant_id": (s.excel_tenant_id or "common").strip(),
            "excel_share_url": s.excel_share_url.strip(),
            "excel_sheet_name": s.excel_sheet_name.strip(),
            "excel_poll_enabled": "1" if s.excel_poll_enabled else "0",
            "excel_poll_interval_sec": str(max(10, int(s.excel_poll_interval_sec or 30))),
            "excel_account_email": s.excel_account_email.strip(),
            "auto_check_updates": "1" if s.auto_check_updates else "0",
            "skipped_update_version": s.skipped_update_version.strip(),
        }
        for k, v in pairs.items():
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, v),
            )
        self.conn.commit()

    # ── Sheet Knowledge Base & AI Feedback Loop ────────────────────────────

    @staticmethod
    def _row_to_knowledge(row: sqlite3.Row) -> KnowledgeCase:
        return KnowledgeCase(
            id=row["id"],
            fingerprint=row["fingerprint"],
            excel_row_number=row["excel_row_number"],
            shift_date=row["shift_date"],
            ticket_id=row["ticket_id"],
            case_type=row["case_type"],
            case_state=row["case_state"],
            operator_name=row["operator_name"],
            provider=row["provider"],
            issue_summary=row["issue_summary"],
            actions_taken=row["actions_taken"],
            reasoning=row["reasoning"],
            conclusion=row["conclusion"],
            escalated_to=row["escalated_to"],
            where_issue_sits=row["where_issue_sits"],
            current_situation=row["current_situation"],
            reviewer_result=row["reviewer_result"],
            first_failed_check=row["first_failed_check"],
            reviewer_notes=row["reviewer_notes"],
            followup_check=row["followup_check"],
            analyzed_by_ai=bool(row["analyzed_by_ai"]),
            synced_at=row["synced_at"],
        )

    def sync_knowledge_cases(
        self,
        items: list[KnowledgeCase],
        *,
        replace_missing: bool = False,
    ) -> tuple[int, int]:
        """Upsert indexed spreadsheet rows into SQLite while preserving analyzed_by_ai flags.

        Returns (total_indexed, new_or_changed_count).
        """
        existing_rows = self.conn.execute(
            "SELECT fingerprint, analyzed_by_ai FROM sheet_knowledge"
        ).fetchall()
        existing_map: dict[str, int] = {r["fingerprint"]: int(r["analyzed_by_ai"]) for r in existing_rows}

        now = datetime.now().isoformat(timespec="seconds")
        seen_fps: set[str] = set()
        new_or_changed = 0

        for kc in items:
            fp = kc.fingerprint.strip()
            if not fp or fp in seen_fps:
                continue
            seen_fps.add(fp)
            if fp in existing_map:
                # Row unchanged — keep analyzed flag, refresh row number & synced timestamp
                self.conn.execute(
                    "UPDATE sheet_knowledge SET excel_row_number = ?, synced_at = ? WHERE fingerprint = ?",
                    (kc.excel_row_number, now, fp),
                )
            else:
                new_or_changed += 1
                self.conn.execute(
                    """
                    INSERT INTO sheet_knowledge (
                        fingerprint, excel_row_number, shift_date, ticket_id, case_type,
                        case_state, operator_name, provider, issue_summary, actions_taken,
                        reasoning, conclusion, escalated_to, where_issue_sits,
                        current_situation, reviewer_result, first_failed_check,
                        reviewer_notes, followup_check, analyzed_by_ai, synced_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        fp,
                        kc.excel_row_number,
                        kc.shift_date,
                        kc.ticket_id,
                        kc.case_type,
                        kc.case_state,
                        kc.operator_name,
                        kc.provider,
                        kc.issue_summary,
                        kc.actions_taken,
                        kc.reasoning,
                        kc.conclusion,
                        kc.escalated_to,
                        kc.where_issue_sits,
                        kc.current_situation,
                        kc.reviewer_result,
                        kc.first_failed_check,
                        kc.reviewer_notes,
                        kc.followup_check,
                        now,
                    ),
                )

        if replace_missing and seen_fps:
            stale = [fp for fp in existing_map if fp not in seen_fps]
            for fp in stale:
                self.conn.execute("DELETE FROM sheet_knowledge WHERE fingerprint = ?", (fp,))

        self.conn.commit()
        total = self.count_knowledge_cases()
        return total, new_or_changed

    def list_knowledge_cases(self, *, only_unanalyzed: bool = False) -> list[KnowledgeCase]:
        where = "WHERE analyzed_by_ai = 0" if only_unanalyzed else ""
        rows = self.conn.execute(
            f"SELECT * FROM sheet_knowledge {where} ORDER BY excel_row_number DESC, id DESC"
        ).fetchall()
        return [self._row_to_knowledge(r) for r in rows]

    def count_knowledge_cases(self, *, only_unanalyzed: bool = False) -> int:
        where = "WHERE analyzed_by_ai = 0" if only_unanalyzed else ""
        cur = self.conn.execute(f"SELECT COUNT(*) AS cnt FROM sheet_knowledge {where}")
        return int(cur.fetchone()["cnt"])

    def mark_knowledge_analyzed(self, fingerprints: list[str] | None = None) -> int:
        """Mark specific fingerprints (or all rows when None) as analyzed_by_ai = 1."""
        if fingerprints is None:
            cur = self.conn.execute("UPDATE sheet_knowledge SET analyzed_by_ai = 1 WHERE analyzed_by_ai = 0")
            self.conn.commit()
            return cur.rowcount
        updated = 0
        for fp in fingerprints:
            cur = self.conn.execute(
                "UPDATE sheet_knowledge SET analyzed_by_ai = 1 WHERE fingerprint = ?", (fp,)
            )
            updated += cur.rowcount
        self.conn.commit()
        return updated

    # ── Learned QA Rules ───────────────────────────────────────────────────

    @staticmethod
    def _row_to_rule(row: sqlite3.Row) -> LearnedRule:
        return LearnedRule(
            id=row["id"],
            title=row["title"],
            category=row["category"],
            rule_text=row["rule_text"],
            source_summary=row["source_summary"],
            active=bool(row["active"]),
            created_at=row["created_at"],
        )

    def list_learned_rules(self, *, active_only: bool = False) -> list[LearnedRule]:
        where = "WHERE active = 1" if active_only else ""
        rows = self.conn.execute(
            f"SELECT * FROM learned_rules {where} ORDER BY active DESC, id DESC"
        ).fetchall()
        return [self._row_to_rule(r) for r in rows]

    def save_learned_rule(self, rule: LearnedRule) -> LearnedRule:
        now = datetime.now().isoformat(timespec="seconds")
        # Prevent exact duplicate titles (case-insensitive) by updating existing rule
        existing = self.conn.execute(
            "SELECT id FROM learned_rules WHERE LOWER(title) = LOWER(?)",
            (rule.title.strip(),),
        ).fetchone()
        target_id = rule.id if rule.id is not None else (existing["id"] if existing else None)
        if target_id is None:
            rule.created_at = rule.created_at or now
            cur = self.conn.execute(
                """
                INSERT INTO learned_rules (title, category, rule_text, source_summary, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.title.strip(),
                    rule.category.strip() or "QA",
                    rule.rule_text.strip(),
                    rule.source_summary.strip(),
                    int(rule.active),
                    rule.created_at,
                ),
            )
            rule.id = cur.lastrowid
        else:
            rule.id = int(target_id)
            self.conn.execute(
                """
                UPDATE learned_rules
                SET title = ?, category = ?, rule_text = ?, source_summary = ?, active = ?
                WHERE id = ?
                """,
                (
                    rule.title.strip(),
                    rule.category.strip() or "QA",
                    rule.rule_text.strip(),
                    rule.source_summary.strip(),
                    int(rule.active),
                    rule.id,
                ),
            )
        self.conn.commit()
        return rule

    def toggle_learned_rule(self, rule_id: int, active: bool) -> None:
        self.conn.execute(
            "UPDATE learned_rules SET active = ? WHERE id = ?", (int(active), rule_id)
        )
        self.conn.commit()

    def delete_learned_rule(self, rule_id: int) -> None:
        self.conn.execute("DELETE FROM learned_rules WHERE id = ?", (rule_id,))
        self.conn.commit()

    # ── AI Feedback Run History ────────────────────────────────────────────

    def record_feedback_run(self, run: AIFeedbackRun) -> AIFeedbackRun:
        run.ran_at = run.ran_at or datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            """
            INSERT INTO ai_feedback_runs (
                ran_at, source_label, rows_analyzed, summary,
                new_scenarios_applied, updated_scenarios_applied,
                lookups_applied, rules_applied
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run.ran_at,
                run.source_label,
                run.rows_analyzed,
                run.summary,
                run.new_scenarios_applied,
                run.updated_scenarios_applied,
                run.lookups_applied,
                run.rules_applied,
            ),
        )
        run.id = cur.lastrowid
        self.conn.commit()
        return run

    def list_feedback_runs(self, limit: int = 10) -> list[AIFeedbackRun]:
        rows = self.conn.execute(
            "SELECT * FROM ai_feedback_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            AIFeedbackRun(
                id=r["id"],
                ran_at=r["ran_at"],
                source_label=r["source_label"],
                rows_analyzed=r["rows_analyzed"],
                summary=r["summary"],
                new_scenarios_applied=r["new_scenarios_applied"],
                updated_scenarios_applied=r["updated_scenarios_applied"],
                lookups_applied=r["lookups_applied"],
                rules_applied=r["rules_applied"],
            )
            for r in rows
        ]
