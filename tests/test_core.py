"""Comprehensive unit & UI smoke tests for GV Support Desk."""

from __future__ import annotations

import csv
import io
import os
from datetime import datetime
from pathlib import Path

import pytest

from app.db.database import Database
from app.db.models import CaseRecord, Scenario
from app.db.seed import get_diagnostic_items, get_glossary_entries, get_initial_scenarios
from app.services.clipboard_excel import (
    build_excel_followup_rows,
    build_excel_main_rows,
    format_html_table,
    format_tsv_rows,
)
from app.services.guardrails import evaluate_case_guardrails
from app.services.handover import (
    export_cases_to_csv,
    generate_escalation_template,
    generate_shift_handover,
)
from app.services.template_engine import (
    BRT_TZ,
    build_column_o_situation,
    build_step0_first_reply,
    convert_brt_to_utc,
    convert_utc_to_brt,
    extract_placeholders,
    render_template,
)


def test_seed_and_database_crud(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    db.seed_if_empty(get_initial_scenarios())

    scenarios = db.list_scenarios()
    assert len(scenarios) == 21
    assert len(db.list_lookup_items("operator")) >= 15
    assert len(db.list_lookup_items("provider")) >= 10

    # Export / Import round-trip
    exported = db.export_scenarios_json()
    count = db.import_scenarios_json(exported)
    assert count == 21

    # Save & retrieve a live open case
    case = CaseRecord(
        shift_date="13/12/2026",
        case_date="13/12/2026",
        shift="19:00-03:00",
        team_member="Murilo Santos",
        ticket_id="Teams - Nova Code",
        case_type="Live",
        case_state="Pending",
        operator_name="TechBridge",
        issue_summary="Round Check",
        actions_taken="Waiting on provider",
        reasoning="Escalated to Evolution",
        conclusion="Hello, Team,\n\nLine two.",
        escalated_to="Evolution",
        recorded="Yes",
        current_situation="Operator (21:18) > Team > Provider (21:26)",
        why_unresolved="Waiting on provider",
        next_action="Follow up with the provider after 24 hours without a reply",
        owner_next_step="Next shift",
    )
    saved = db.save_case(case)
    assert saved.id is not None
    assert db.count_open_cases() == 1
    assert db.get_case(saved.id).ticket_id == "Teams - Nova Code"

    db.close()


def test_excel_clipboard_columns_and_multiline_preservation() -> None:
    case = CaseRecord(
        shift_date="13/12/2026",
        case_date="13/12/2026",
        shift="19:00-03:00",
        team_member="Murilo Santos",
        ticket_id="Teams - Nova Code",
        case_type="Live",
        case_state="Pending",
        operator_name="TechBridge",
        issue_summary="Open Round",
        actions_taken="Solved by me",
        reasoning="Timeout + ISF",
        conclusion="Hello, Team,\n\nThank you for reaching out.\n\nBest regards.",
        escalated_to="",
        recorded="Yes",
        current_situation="Operator (21:18) > Team > Resolved (21:24)",
        estimated_resolution_time="",
        provider="Evolution",
        priority="Normal",
        escalate_now="No",
        why_unresolved="Waiting on provider",
        next_action="Follow up after 24h",
        follow_up_customer="No",
        next_update_due="",
        owner_next_step="Next shift",
        last_updated="BR 21:26 - 13/12/2026",
    )

    main_ap = build_excel_main_rows([case], include_optional=False)
    assert len(main_ap) == 1
    assert len(main_ap[0]) == 16  # Exact Columns A-P

    main_az = build_excel_main_rows([case], include_optional=True)
    assert len(main_az[0]) == 26  # Exact Columns A-Z

    fu = build_excel_followup_rows([case])
    assert len(fu[0]) == 8  # Exact Columns AS-AZ

    # TSV must round-trip cleanly via csv.reader with multiline cell intact
    tsv = format_tsv_rows(main_ap)
    parsed = list(csv.reader(io.StringIO(tsv), delimiter="\t"))
    assert len(parsed) == 1
    assert len(parsed[0]) == 16
    assert "\n\nThank you" in parsed[0][11]

    # Single-line TSV mode flattens internal cell newlines cleanly onto one row
    tsv_flat = format_tsv_rows(main_ap, single_line=True)
    assert "\n" not in tsv_flat
    parsed_flat = list(csv.reader(io.StringIO(tsv_flat), delimiter="\t"))
    assert len(parsed_flat) == 1
    assert len(parsed_flat[0]) == 16
    assert "Hello, Team, Thank you for reaching out. Best regards." == parsed_flat[0][11]

    # Legacy HTML mode uses clean <td> with same-cell <br> and no forced text number-format override
    html_out = format_html_table(main_ap)
    assert 'mso-data-placement:same-cell;' in html_out
    assert "mso-number-format" not in html_out
    assert html_out.count("<td>") == 16

    # Default copy_rows_to_clipboard(mode='tsv_only') must put ONLY plain text (no text/html) on clipboard
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from app.services.clipboard_excel import copy_rows_to_clipboard

    _app = QApplication.instance() or QApplication([])
    copy_rows_to_clipboard(main_ap, mode="tsv_only")
    md = QGuiApplication.clipboard().mimeData()
    assert md.hasText()
    assert not md.hasHtml()


def test_template_engine_column_o_and_timezones() -> None:
    tpl = "Hello, regarding [Player ID] on [Game] (Round [Round ID]) and [Player ID]."
    assert extract_placeholders(tpl) == ["Player ID", "Game", "Round ID"]
    rendered = render_template(tpl, {"Player ID": "1462237", "Game": "Crazy Time"})
    assert "1462237" in rendered
    assert "Crazy Time" in rendered
    assert "[Round ID]" in rendered  # unfilled preserved for QA guardrail

    col_o = build_column_o_situation("21:18", "Provider", "21:26", "Evolution")
    assert col_o == "Operator (21:18) > Team > Provider (Evolution) (21:26)"

    col_o_res = build_column_o_situation("21:18", "Resolved", "21:24")
    assert col_o_res == "Operator (21:18) > Team > Resolved (21:24)"

    # BRT 21:35 on 13/12/2026 -> UTC 00:35 on 14/12/2026
    ref = datetime(2026, 12, 13, 21, 35, tzinfo=BRT_TZ)
    assert convert_brt_to_utc("21:35", base_date=ref) == "00:35 UTC (14/12/2026)"
    assert convert_utc_to_brt("14/12/2026 00:35") == "21:35 BRT (13/12/2026)"

    first = build_step0_first_reply(["the game name and ID", "a screenshot"])
    assert "the game name and ID, and a screenshot" in first


def test_guardrails_detect_reviewer_pitfalls() -> None:
    # Money case not escalated + unfilled placeholder + provider leak + closed-but-waiting
    bad_case = CaseRecord(
        ticket_id="Teams - Nova Code",
        operator_name="TechBridge",
        case_type="Live",
        case_state="Closed",
        issue_summary="Balance discrepancy on [Round ID]",
        actions_taken="Solved by me",
        conclusion="Attached is the Provider Request and player committed fraud.",
        current_situation="Operator (21:00) > Team > Waiting Provider (21:10)",
        money_involved="Yes",
        operators_affected="3",
    )
    alerts = evaluate_case_guardrails(bad_case)
    codes = {a.code for a in alerts}
    assert "UNFILLED_PLACEHOLDER" in codes
    assert "MONEY_NOT_ESCALATED" in codes
    assert "GENERAL_ISSUE_NOT_ESCALATED" in codes
    assert "CLOSED_BUT_WAITING" in codes
    assert "PROVIDER_DATA_LEAK" in codes
    assert "FRAUD_IMPLIED" in codes

    # Clean case passes all checks
    good_case = CaseRecord(
        ticket_id="Teams - Nova Code",
        operator_name="TechBridge",
        case_type="Live",
        case_state="Closed",
        issue_summary="Round Details",
        actions_taken="Information only",
        conclusion="Hello, Team, please find the requested round details attached.",
        current_situation="Operator (21:00) > Team > Resolved (21:05)",
    )
    ok_alerts = evaluate_case_guardrails(good_case)
    assert len(ok_alerts) == 1
    assert ok_alerts[0].code == "ALL_CLEAR"


def test_handover_escalation_and_csv_export() -> None:
    c1 = CaseRecord(
        ticket_id="Teams - HOCO",
        operator_name="HOCO",
        case_state="Pending",
        issue_summary="Game Unavailable",
        why_unresolved="Waiting on provider",
        next_action="Follow up with Evolution after 24h",
        owner_next_step="Next shift",
        player_id="99123",
        round_id="R-999",
    )
    c2 = CaseRecord(
        ticket_id="P-5391",
        operator_name="b2bworld",
        case_state="Closed",
        issue_summary="Round Details",
        actions_taken="Information only",
        current_situation="Operator (19:10) > Team > Resolved (19:15)",
    )

    ho = generate_shift_handover([c1, c2])
    assert "Open:" in ho and "Teams - HOCO" in ho
    assert "Done:" in ho and "P-5391" in ho
    assert "Follow-ups:" in ho and "Follow up with Evolution" in ho

    esc = generate_escalation_template(c1)
    assert "Summary:" in esc and "Evidence:" in esc and "R-999" in esc

    csv_text = export_cases_to_csv([c1, c2])
    parsed = list(csv.reader(io.StringIO(csv_text)))
    assert len(parsed) == 3  # header + 2 rows
    assert len(parsed[0]) == 16 + 10 + 8


def test_runbooks_and_glossary_populated() -> None:
    assert len(get_diagnostic_items()) >= 14
    assert len(get_glossary_entries()) >= 35


def test_pyside6_ui_smoke(tmp_path: Path) -> None:
    """Headless offscreen smoke test ensuring all 4 views mount, switch, and toggle theme cleanly."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from app.ui.icons import APP_ICON_PNG, APP_ICON_SVG, make_app_icon
    from app.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    assert APP_ICON_SVG.exists() and APP_ICON_PNG.exists()
    app_icon = make_app_icon()
    assert not app_icon.isNull()
    db = Database(tmp_path / "ui_test.db")
    db.seed_if_empty(get_initial_scenarios())

    win = MainWindow(db)
    win.show()
    app.processEvents()

    # Apply a scenario, fill ticket/operator, save to shift queue
    assert win.quick_case_view.apply_scenario_by_code("FRD-EVO-OVER5K")
    win.quick_case_view.ticket_id_input.setText("Teams - Nova Code")
    win.quick_case_view.operator_combo.setCurrentText("TechBridge")
    win.quick_case_view.variable_bar.set_value("Player ID", "1462237")
    win.quick_case_view.save_current_case()
    assert db.count_open_cases() == 1

    # Switch through all 4 views & toggle Light/Dark theme
    for idx in range(4):
        win.switch_page(idx)
        app.processEvents()

    win._toggle_theme()
    app.processEvents()
    assert win.settings.theme == "light"

    win._toggle_theme()
    app.processEvents()
    assert win.settings.theme == "dark"

    win.close()
    db.close()


def test_sheet_sync_csv_xlsx_and_clipboard(tmp_path: Path) -> None:
    """Validate read-only parsing of Backlog Cases .csv, .xlsx workbooks, and clipboard TSV."""
    import openpyxl

    from app.services.sheet_sync import (
        find_latest_spreadsheet,
        load_spreadsheet_file,
        parse_clipboard_tsv,
    )

    headers = [
        "Shift Date", "Case Date", "Shift", "Team member", "Ticket ID", "Type",
        "Case State", "Operator / Customer", "Issue summary (what was reported)",
        "Actions taken", "Reasoning (why you concluded this)",
        "Conclusion (reply sent or proposed)", "Escalated to",
        "Recorded in ticket and / or handover?",
        "Current ticket situation (Live + In Progress / Pending)",
        "Estimated resolution time",
    ]

    csv_path = tmp_path / "backlog_sample.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["", "Case Log header"])
        writer.writerow(["", "Do not type in grey"])
        writer.writerow(["MANDATORY"] * 16)
        writer.writerow(headers)
        writer.writerow([
            "13/12/2026", "13/12/2026", "19:00-03:00", "Analyst A", "Teams - Sample Op",
            "Live", "In Progress", "SampleOp", "Round Check", "Waiting on provider",
            "Escalated to provider", "Hello, Team.", "Provider", "Yes",
            "Operator (21:10) > Team > Provider (21:18)", "",
        ])
        writer.writerow([
            "13/12/2026", "13/12/2026", "19:00-03:00", "Analyst A", "P-1001",
            "Live", "Closed", "SampleOp", "Round Details", "Information only",
            "Sent hand history", "Hello, Team.", "", "Yes",
            "Operator (20:00) > Team > Resolved (20:05)", "",
        ])
        writer.writerow([""] * 16)  # blank template row must be skipped

    snap = load_spreadsheet_file(csv_path)
    assert not snap.error
    assert len(snap.rows) == 2
    assert len(snap.open_rows()) == 1
    dups = snap.find_open_by_ticket("Teams - Sample Op")
    assert len(dups) == 1
    alerts = evaluate_case_guardrails(
        CaseRecord(
            ticket_id="Teams - Sample Op",
            operator_name="SampleOp",
            issue_summary="Round Check",
            conclusion="Hello, Team.",
        ),
        open_sheet_matches=dups,
    )
    assert any(a.code == "DUPLICATE_OPEN_TICKET" for a in alerts)

    # Create a realistic .xlsx workbook with Case Log tab and verify read-only parsing
    watch_dir = tmp_path / "sheet_sync"
    watch_dir.mkdir()
    xlsx_path = watch_dir / "Backlog Cases.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Case Log"
    ws.append(["", "Case Log header"])
    ws.append(["", "Do not type in grey"])
    ws.append(["MANDATORY"] * 16)
    ws.append(headers)
    ws.append(
        [
            "13/12/2026", "13/12/2026", "19:00-03:00", "Analyst A", "Teams - HOCO",
            "Live", "Pending", "HOCO", "Game Launch Failure", "Waiting on provider",
            "Checked logs", "Hello, Team.", "Provider", "Yes",
            "Operator (21:10) > Team > Provider (21:18)", "",
        ]
    )
    wb.save(xlsx_path)

    assert find_latest_spreadsheet(watch_dir) == xlsx_path
    xsnap = load_spreadsheet_file(xlsx_path)
    assert not xsnap.error
    assert len(xsnap.rows) == 1
    assert xsnap.rows[0].case.ticket_id == "Teams - HOCO"
    assert xsnap.rows[0].excel_row_number == 5

    # Clipboard quick sync test (headerless TSV row copied from Excel Online)
    tsv_line = "\t".join(
        [
            "13/12/2026", "13/12/2026", "19:00-03:00", "Analyst A", "P-9999",
            "Live", "In Progress", "Slotgrator", "Round Check", "Escalated",
            "Checking", "Hello", "Provider", "Yes", "Operator (22:00) > Team > Provider (22:05)", "",
        ]
    )
    csnap = parse_clipboard_tsv(tsv_line)
    assert not csnap.error
    assert len(csnap.rows) == 1
    assert csnap.rows[0].case.ticket_id == "P-9999"


def test_tactile_microinteractions_and_feedback(tmp_path: Path) -> None:
    """Verify tactile motion helpers, inline button confirmations, variable states, and animated toast."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QPushButton

    from app.ui.main_window import MainWindow
    from app.ui.motion import (
        flash_button_confirm,
        install_tactile_feedback,
        pulse_widget,
        set_button_base_text,
        shake_widget,
    )

    app = QApplication.instance() or QApplication([])
    flt1 = install_tactile_feedback(app)
    flt2 = install_tactile_feedback(app)
    assert flt1 is not None and flt1 is flt2

    # Rapid re-click confirmation safety & base text preservation
    btn = QPushButton("Copy Excel A-P")
    btn.show()
    app.processEvents()
    flash_button_confirm(btn, "Copied A-P", kind="ok", duration_ms=50)
    assert btn.text() == "Copied A-P"
    assert btn.property("feedback") == "ok"
    # Second click mid-flash must not overwrite original base text
    flash_button_confirm(btn, "Copied A-P", kind="ok", duration_ms=50)
    set_button_base_text(btn, "Copy Excel A-Z")
    # Force controller restore
    ctrl = btn.findChild(object, "_ButtonConfirmController")
    assert ctrl is not None
    ctrl.restore()
    assert btn.text() == "Copy Excel A-Z"
    assert btn.property("feedback") == ""
    btn.close()

    # Full MainWindow integration: VariableBar varState, dirty/saved pill, Guardrail attention, Toast & Clocks
    db = Database(tmp_path / "tactile_ui.db")
    db.seed_if_empty(get_initial_scenarios())
    win = MainWindow(db)
    win.show()
    app.processEvents()

    assert win.quick_case_view.apply_scenario_by_code("RND-BAL-MULTIWAGER")
    app.processEvents()
    # Required placeholder starts missing, transitions to filled
    round_edit = win.quick_case_view.variable_bar._inputs["Round ID"]
    assert round_edit.property("varState") == "missing"
    win.quick_case_view.variable_bar.set_value("Round ID", "R-88210")
    assert round_edit.property("varState") == "filled"

    # Guardrail attention nudge + non-blocking copy confirmation
    assert win.quick_case_view.guardrail_banner.has_errors()
    win.quick_case_view.copy_excel_main()
    app.processEvents()
    assert "Copied Excel" in win.quick_case_view.copy_excel_btn.text()
    assert win.toast.isVisible()

    # Save updates status pill & button inline confirmation
    win.quick_case_view.save_current_case()
    app.processEvents()
    assert "Saved #" in win.quick_case_view.save_case_btn.text()
    assert "Saved #" in win.quick_case_view.case_status_pill.text()

    # Click-to-copy live clocks & dismissable toast
    win._copy_utc_clock()
    app.processEvents()
    assert win.toast.isVisible()
    win.toast.dismiss()
    pulse_widget(win.quick_case_view.mand_panel, "ok", "dark", duration_ms=40)
    shake_widget(win.quick_case_view.guardrail_banner, amplitude=3.0, duration_ms=40)
    app.processEvents()

    win.close()
    db.close()


def test_ai_cli_provider_agy_command_and_parsing() -> None:
    """Verify agy print-mode argv building, JSON envelope parsing, and generic CLI fallback."""
    import json

    from app.services.ai.base import AIRequest
    from app.services.ai.cli_provider import CLIAIProvider
    from app.services.ai.tasks import (
        TICKET_EXTRACTION_SCHEMA,
        build_extract_ticket_request,
        build_polish_reply_request,
    )

    agy = CLIAIProvider("agy -p --model gemini-4-hydrogen-low", timeout_seconds=30)
    assert agy.is_agy()

    req = build_extract_ticket_request(
        "TechBridge (21:14): player 1462237 open round R-555 on Crazy Time, 5400 EUR Evolution",
        scenarios=get_initial_scenarios(),
        operators=["TechBridge", "HOCO"],
        providers=["Evolution", "Pragmatic"],
    )
    cmd, stdin_data = agy.build_command_and_stdin(req)
    assert stdin_data is None
    assert cmd[0] == "agy"
    assert cmd.count("-p") == 1
    assert "--disable-slash-commands" in cmd
    assert "--output-format" in cmd and "json" in cmd
    assert "--json-schema" in cmd
    assert "--print-timeout" in cmd and "30s" in cmd

    # Parse real agy envelope format (even with leading status log line)
    envelope = {
        "conversation_id": "abc-123",
        "status": "SUCCESS",
        "response": '{"ticket_id":"Teams - TechBridge"}',
        "duration_seconds": 2.4,
        "structured_output": {
            "ticket_id": "Teams - TechBridge",
            "operator_name": "TechBridge",
            "provider": "Evolution",
            "player_id": "1462237",
            "round_id": "R-555",
            "game_name": "Crazy Time",
            "amount_eur": "5400",
            "money_involved": "Yes",
            "operator_msg_time": "21:14",
            "issue_summary": "Evolution legitimacy check above 5k",
            "suggested_scenario_code": "FRD-EVO-OVER5K",
            "confidence_note": "Extracted player, round, amount, and Evolution scenario.",
        },
        "usage": {"total_tokens": 900},
    }
    res = agy._parse_agy_output(0, f"Fetching...\n{json.dumps(envelope)}", "", 2.5, req)
    assert res.ok
    assert res.structured_output is not None
    assert res.structured_output["suggested_scenario_code"] == "FRD-EVO-OVER5K"
    assert res.duration_seconds == 2.4
    assert res.raw_metadata["total_tokens"] == "900"

    # Polish request must not include json_schema and uses text response from envelope
    polish_req = build_polish_reply_request("hi team round checked ok thanks")
    pcmd, _ = agy.build_command_and_stdin(polish_req)
    assert "--json-schema" not in pcmd
    pres = agy._parse_agy_output(
        0,
        json.dumps({"status": "SUCCESS", "response": "Hello, Team,\n\nEverything looks normal.\n\nBest regards."}),
        "",
        1.8,
        polish_req,
    )
    assert pres.ok
    assert "Hello, Team," in pres.text

    # Test multimodal image staging flags (--add-dir + Attached Screenshots prompt section)
    img_req = build_extract_ticket_request(
        "",
        scenarios=get_initial_scenarios(),
        operators=["TechBridge"],
        providers=["Evolution"],
        analyst_context="Checked Backoffice: timeout + ISF on operator side, closing case.",
        image_paths=["/tmp/fake_print.png"],
    )
    assert img_req.image_paths == ["/tmp/fake_print.png"]
    icmd, _ = agy.build_command_and_stdin(
        img_req,
        staged_images=[Path("/tmp/stage/screenshot_1.png")],
        add_dir=Path("/tmp/stage"),
    )
    assert "--add-dir" in icmd and "/tmp/stage" in icmd
    assert "screenshot_1.png" in icmd[icmd.index("-p") + 1]
    assert "Analyst Notes / Extra Context" in icmd[icmd.index("-p") + 1]

    # Generic non-agy CLI keeps stdin prompt piping
    ollama = CLIAIProvider("ollama run llama3")
    assert not ollama.is_agy()
    ocmd, ostdin = ollama.build_command_and_stdin(AIRequest(task="polish_reply", user_input="hello"))
    assert ocmd == ["ollama", "run", "llama3"]
    assert ostdin is not None and "hello" in ostdin


def test_ai_autofill_and_polish_ui_flow(tmp_path: Path) -> None:
    """End-to-end headless UI test for AI Auto-Fill dialog and async AI Polish + Undo."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import time

    from PySide6.QtWidgets import QApplication

    from app.services.ai.base import AIProvider, AIRequest, AIResponse
    from app.ui.main_window import MainWindow
    from app.ui.widgets.ai_extract_dialog import AIExtractDialog

    class _FakeAIProvider(AIProvider):
        def is_available(self) -> bool:
            return True

        def run(self, request: AIRequest) -> AIResponse:
            if request.task == "extract_ticket_fields":
                return AIResponse(
                    ok=True,
                    text="{}",
                    duration_seconds=0.4,
                    structured_output={
                        "ticket_id": "Teams - Nova Code",
                        "operator_name": "TechBridge",
                        "provider": "Evolution",
                        "player_id": "1462237",
                        "round_id": "R-99210",
                        "game_name": "Crazy Time",
                        "amount_eur": "5400",
                        "money_involved": "Yes",
                        "operator_msg_time": "21:14",
                        "issue_summary": "Evolution Legitimacy Check (>5k)",
                        "suggested_scenario_code": "FRD-EVO-OVER5K",
                        "case_state": "Pending",
                        "actions_taken": "Waiting on provider",
                        "escalated_to": "Evolution",
                        "where_issue_sits": "Provider",
                        "reasoning": "30-day cumulative net win exceeds 5,000 EUR; escalated to Evolution Risk Team.",
                        "conclusion_draft": "",
                        "next_action": "Follow up with Evolution after 24 hours",
                        "confidence_note": "Matched Evolution >5k legitimacy scenario from context & screenshot.",
                    },
                    raw_metadata={"cli": "agy"},
                )
            return AIResponse(
                ok=True,
                text="Hello, Team,\n\nThank you for reaching out. We have escalated Player 1462237 to Evolution.\n\nBest regards.",
                duration_seconds=0.3,
                raw_metadata={"cli": "agy"},
            )

    app = QApplication.instance() or QApplication([])
    db = Database(tmp_path / "ai_ui.db")
    db.seed_if_empty(get_initial_scenarios())
    win = MainWindow(db)
    fake = _FakeAIProvider()
    win.quick_case_view._ai_provider_override = fake
    win.show()
    app.processEvents()

    # 1. Test AIExtractDialog with screenshot + analyst context (no operator message required!)
    dlg = AIExtractDialog(
        win.settings,
        win.quick_case_view._scenarios,
        db.list_lookup_items("operator"),
        db.list_lookup_items("provider"),
        theme="dark",
        provider_override=fake,
        parent=win,
    )
    from app.ui.icons import APP_ICON_PNG

    assert dlg.add_image_file(APP_ICON_PNG)
    assert len(dlg.attached_images) == 1
    dlg.context_edit.setPlainText("Checked Backoffice: 5400 EUR net win, escalated to Evolution.")
    dlg.start_extraction()
    deadline = time.monotonic() + 5.0
    while dlg.extracted_data is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert dlg.extracted_data is not None
    assert dlg.apply_btn.isEnabled()
    filled = win.quick_case_view.apply_ai_extraction(
        dlg.extracted_data,
        apply_scenario=True,
        apply_context_texts=True,
    )
    assert filled >= 10
    assert win.quick_case_view.ticket_id_input.text() == "Teams - Nova Code"
    assert win.quick_case_view.operator_combo.currentText() == "TechBridge"
    assert win.quick_case_view.variable_bar.get_values()["Player ID"] == "1462237"
    assert win.quick_case_view.op_time_input.text() == "21:14"
    assert win.quick_case_view.amount_eur_input.text() == "5400"
    assert win.quick_case_view.case_state_combo.currentText() == "Pending"
    assert "5,000 EUR" in win.quick_case_view.reasoning_edit.toPlainText()
    assert "Evolution after 24 hours" in win.quick_case_view.next_action_input.text()
    dlg.close()

    # 2. Test async AI Polish + Undo restoration
    original_reply = win.quick_case_view.conclusion_edit.toPlainText()
    win.quick_case_view.polish_reply_with_ai()
    deadline = time.monotonic() + 5.0
    while not win.quick_case_view.ai_undo_polish_btn.isVisible() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert win.quick_case_view.ai_undo_polish_btn.isVisible()
    assert "escalated Player 1462237 to Evolution" in win.quick_case_view.conclusion_edit.toPlainText()

    win.quick_case_view.undo_polish_reply()
    assert win.quick_case_view.conclusion_edit.toPlainText() == original_reply
    assert not win.quick_case_view.ai_undo_polish_btn.isVisible()

    win.close()
    db.close()


def test_packaging_assets_and_windows_cli_detection() -> None:
    from app.config import APP_VERSION, ASSETS_DIR
    from app.services.ai.cli_provider import CLIAIProvider

    assert APP_VERSION == "0.2.0"
    for filename in (
        "app-icon.svg",
        "app-icon.png",
        "app-icon.ico",
        "check-dark.svg",
        "check-light.svg",
        "chevron-dark.svg",
        "chevron-light.svg",
        "chevron-accent-dark.svg",
        "chevron-accent-light.svg",
    ):
        asset = ASSETS_DIR / filename
        assert asset.is_file() and asset.stat().st_size > 0, f"Missing bundled asset: {filename}"

    # Verify Windows .exe/.cmd agy detection works cross-platform
    assert CLIAIProvider("agy.exe --model gemini-4-hydrogen-low").is_agy()
    assert CLIAIProvider("agy.cmd").is_agy()
    assert CLIAIProvider("/home/user/.local/bin/agy").is_agy()




