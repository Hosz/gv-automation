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
    from app.config import ESCALATED_TO_OPTIONS
    for sc in scenarios:
        assert sc.default_escalated_to in ESCALATED_TO_OPTIONS
        assert sc.response_template.startswith("Hello Team!\nThank you for reaching out.\n\n")
        assert sc.response_template.endswith(
            "Please let us know if you need any further assistance!\nBest regards."
        )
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

    # Apply a scenario, verify Practice omits Column O and Live restores it
    assert win.quick_case_view.apply_scenario_by_code("FRD-EVO-OVER5K")
    assert win.quick_case_view.build_case_record().current_situation != ""
    win.quick_case_view.btn_practice.click()
    app.processEvents()
    practice_rec = win.quick_case_view.build_case_record()
    assert practice_rec.case_type == "Practice"
    assert practice_rec.current_situation == ""
    assert build_excel_main_rows([practice_rec])[0][14] == ""
    win.quick_case_view.btn_live.click()
    app.processEvents()
    assert win.quick_case_view.build_case_record().current_situation != ""

    win.quick_case_view.ticket_id_input.setText("Teams - Nova Code")
    win.quick_case_view.operator_combo.setCurrentText("TechBridge")
    win.quick_case_view.variable_bar.set_value("Player ID", "1462237")
    win.quick_case_view.save_current_case()
    assert db.count_open_cases() == 1

    # Switch to Shift Queue and verify clicking a ticket opens the Ticket Details tab
    win.switch_page(2)
    app.processEvents()
    assert win.shift_queue_view.table.rowCount() >= 1
    win.shift_queue_view._on_local_cell_clicked(0, 2)
    app.processEvents()
    assert win.shift_queue_view.btn_details_tab.isChecked()
    assert win.shift_queue_view.right_stack.currentIndex() == 1
    assert win.shift_queue_view.detail_panel.ticket_title_lbl.text() == "Teams - Nova Code"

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
            "Checked logs at https://logs.example.com/launch/42", "Hello, Team.", "Provider", "Yes",
            "Operator (21:10) > Team > Provider (21:18)", "",
        ]
    )
    # Attach a native Excel cell hyperlink on Ticket ID (Column E, Row 5)
    ws.cell(row=5, column=5).hyperlink = "https://backoffice.example.com/tickets/hoco-1"
    wb.save(xlsx_path)

    assert find_latest_spreadsheet(watch_dir) == xlsx_path
    xsnap = load_spreadsheet_file(xlsx_path)
    assert not xsnap.error
    assert len(xsnap.rows) == 1
    assert xsnap.rows[0].case.ticket_id == "Teams - HOCO"
    assert xsnap.rows[0].excel_row_number == 5
    xlinks = dict(xsnap.rows[0].links)
    assert xlinks.get("Ticket ID") == "https://backoffice.example.com/tickets/hoco-1"
    assert xlinks.get("Reasoning") == "https://logs.example.com/launch/42"

    # Clipboard quick sync test (headerless TSV + Excel Online HTML <a href> hyperlink)
    tsv_line = "\t".join(
        [
            "13/12/2026", "13/12/2026", "19:00-03:00", "Analyst A", "P-9999",
            "Live", "In Progress", "Slotgrator", "Round Check", "Escalated",
            "Checking", "Hello", "Provider", "Yes", "Operator (22:00) > Team > Provider (22:05)", "",
        ]
    )
    html_clip = (
        '<table><tr><td>13/12/2026</td><td>13/12/2026</td><td>19:00-03:00</td><td>Analyst A</td>'
        '<td><a href="https://backoffice.example.com/tickets/P-9999">P-9999</a></td>'
        '<td>Live</td><td>In Progress</td><td>Slotgrator</td><td>Round Check</td><td>Escalated</td>'
        '<td>Checking</td><td>Hello</td><td>Provider</td><td>Yes</td>'
        '<td>Operator (22:00) &gt; Team &gt; Provider (22:05)</td><td></td></tr></table>'
    )
    csnap = parse_clipboard_tsv(tsv_line, html_text=html_clip)
    assert not csnap.error
    assert len(csnap.rows) == 1
    assert csnap.rows[0].case.ticket_id == "P-9999"
    assert ("Ticket ID", "https://backoffice.example.com/tickets/P-9999") in csnap.rows[0].links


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

    from app.config import normalize_escalated_to
    from app.services.ai.base import AIRequest
    from app.services.ai.cli_provider import CLIAIProvider
    from app.services.ai.tasks import (
        SHEET_LEARNING_SCHEMA,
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
    assert "BOTTOM-TO-TOP" in img_req.system_prompt
    assert "Start Date" in img_req.system_prompt
    assert TICKET_EXTRACTION_SCHEMA["properties"]["escalated_to"]["enum"] == [
        "None",
        "Provider",
        "Internal Team (Alex / Genimir / Pedro)",
    ]
    assert SHEET_LEARNING_SCHEMA["properties"]["new_scenarios"]["items"]["properties"][
        "default_escalated_to"
    ]["enum"] == [
        "None",
        "Provider",
        "Internal Team (Alex / Genimir / Pedro)",
    ]

    # Regression guard: Gemini/agy rejects empty string ("") inside any JSON Schema enum with 400 INVALID_ARGUMENT
    def _assert_no_empty_enum_values(node: object) -> None:
        if isinstance(node, dict):
            if "enum" in node and isinstance(node["enum"], list):
                assert all(v != "" for v in node["enum"]), f"Empty enum value found: {node['enum']}"
            for child in node.values():
                _assert_no_empty_enum_values(child)
        elif isinstance(node, list):
            for item in node:
                _assert_no_empty_enum_values(item)

    _assert_no_empty_enum_values(TICKET_EXTRACTION_SCHEMA)
    _assert_no_empty_enum_values(SHEET_LEARNING_SCHEMA)

    assert normalize_escalated_to("") == ""
    assert normalize_escalated_to("None") == ""
    assert normalize_escalated_to("N/A") == ""
    assert normalize_escalated_to("-") == ""
    assert normalize_escalated_to("Evolution") == "Provider"
    assert normalize_escalated_to("Internal Team") == "Internal Team (Alex / Genimir / Pedro)"
    assert "case_date" in TICKET_EXTRACTION_SCHEMA["properties"]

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
                        "ticket_id": "P-7072",
                        "case_date": "2026-12-16",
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
                        "reasoning": "30-day net win exceeds 5,000 EUR; escalated to provider.",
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
    assert win.quick_case_view.ticket_id_input.text() == "P-7072"
    assert win.quick_case_view.case_date_input.text() == "16/12/2026"
    assert win.quick_case_view.operator_combo.currentText() == "TechBridge"
    assert win.quick_case_view.escalated_combo.currentText() == "Provider"
    assert not win.quick_case_view.escalated_combo.isEditable()
    assert win.quick_case_view.variable_bar.get_values()["Player ID"] == "1462237"
    assert win.quick_case_view.op_time_input.text() == "21:14"
    assert win.quick_case_view.amount_eur_input.text() == "5400"
    assert win.quick_case_view.case_state_combo.currentText() == "Pending"
    assert "5,000 EUR" in win.quick_case_view.reasoning_edit.toPlainText()
    assert "Evolution after 24 hours" in win.quick_case_view.next_action_input.text()
    dlg.close()

    # 1b. Switching to another scenario must NOT carry over AI/scenario edits (variables, amount, provider, text)
    assert win.quick_case_view.apply_scenario_by_code("RND-DETAILS")
    assert win.quick_case_view.variable_bar.get_values().get("Player ID", "") == ""
    assert win.quick_case_view.amount_eur_input.text() == ""
    assert win.quick_case_view.provider_combo.currentText() == ""
    assert win.quick_case_view.escalated_combo.currentText() == ""
    assert win.quick_case_view.conclusion_edit.toPlainText().startswith(
        "Hello Team!\nThank you for reaching out.\n\n"
    )
    assert win.quick_case_view.conclusion_edit.toPlainText().endswith(
        "Please let us know if you need any further assistance!\nBest regards."
    )
    # Restore FRD-EVO-OVER5K for Polish test below
    assert win.quick_case_view.apply_scenario_by_code("FRD-EVO-OVER5K")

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

    assert APP_VERSION == "0.4.0"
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


def test_sheet_learning_indexing_retrieval_and_guardrails(tmp_path: Path) -> None:
    """Verify incremental delta indexing, approved few-shot retrieval, insights, and QA checks."""
    from app.db.models import SheetCaseRow
    from app.services.sheet_learning import (
        compute_sheet_insights,
        find_similar_knowledge_cases,
        select_rows_for_learning,
        sync_snapshot_to_knowledge_db,
        validate_suggested_scenario,
    )
    from app.services.sheet_sync import SheetSnapshot

    db = Database(tmp_path / "learn_unit.db")
    db.seed_if_empty(get_initial_scenarios())

    row_pass = SheetCaseRow(
        excel_row_number=10,
        case=CaseRecord(
            shift_date="17/12/2026",
            ticket_id="Teams - NovaOp",
            case_type="Live",
            case_state="Closed",
            operator_name="NovaBrand",
            provider="Evolution",
            issue_summary="Bonus buy round stuck pending settlement",
            actions_taken="Solved by me",
            reasoning="Confirmed round settled on Evolution Backoffice after 2 minutes.",
            conclusion="Hello, Team,\n\nWe confirmed the bonus buy round settled normally.\n\nBest regards.",
        ),
        reviewer_result="Pass",
        reviewer_notes="PASS",
    )
    row_fail = SheetCaseRow(
        excel_row_number=11,
        case=CaseRecord(
            shift_date="17/12/2026",
            ticket_id="Teams - BadOp",
            case_type="Live",
            case_state="Closed",
            operator_name="NovaBrand",
            provider="Evolution",
            issue_summary="Bonus buy round stuck pending settlement",
            actions_taken="Solved by me",
            reasoning="Bad guess without checking logs.",
            conclusion="We promise to credit your balance soon.",
        ),
        reviewer_result="Fail",
        first_failed_check="Missing evidence",
        reviewer_notes="Never promise balance credit and always attach Backoffice evidence.",
    )
    snap1 = SheetSnapshot(
        source_path=tmp_path / "backlog.csv",
        source_label="backlog.csv",
        rows=[row_fail, row_pass],
    )

    s1 = sync_snapshot_to_knowledge_db(db, snap1)
    assert s1.total_indexed == 2
    assert s1.new_or_changed == 2
    assert s1.unanalyzed_count == 2

    # Few-shot retrieval MUST return Pass case and strictly exclude Fail case
    matches = find_similar_knowledge_cases(db, "NovaBrand bonus buy round stuck Evolution", limit=3)
    assert len(matches) == 1
    assert matches[0].ticket_id == "Teams - NovaOp"

    # Deterministic insights detect unlisted operator + reviewer breakdown
    ins = compute_sheet_insights(db)
    assert ins.reviewer_counts == {"Pass": 1, "Fail": 1}
    assert ins.top_failed_checks == [("Missing evidence", 1)]
    assert any(name == "NovaBrand" and cnt == 2 for name, cnt in ins.unlisted_operators)

    # Mark analyzed -> unchanged re-sync produces 0 new/changed
    db.mark_knowledge_analyzed()
    s2 = sync_snapshot_to_knowledge_db(db, snap1)
    assert s2.total_indexed == 2
    assert s2.new_or_changed == 0
    assert s2.unanalyzed_count == 0

    # Updating row 11 replaces stale fingerprint cleanly (no duplicate rows) and flags only 1 unanalyzed
    row_fail.case.reasoning = "Escalated with full evidence attached."
    row_fail.reviewer_result = "Pass"
    s3 = sync_snapshot_to_knowledge_db(db, snap1)
    assert s3.total_indexed == 2
    assert s3.new_or_changed == 1
    assert s3.unanalyzed_count == 1
    delta_rows = select_rows_for_learning(db, mode="delta")
    assert len(delta_rows) == 1
    assert delta_rows[0].ticket_id == "Teams - BadOp"

    # Guardrail validator catches unsafe AI scenario templates while allowing clean ones
    bad_warnings = validate_suggested_scenario(
        {
            "title": "Leaky Scenario",
            "response_template": "Here is the Provider Response: player committed fraud and will credit soon.",
        }
    )
    assert len(bad_warnings) >= 2
    money_none_warnings = validate_suggested_scenario(
        {
            "title": "Unescalated Balance Scenario",
            "default_escalated_to": "None",
            "is_money_related": True,
            "response_template": "Hello Team!\nThank you for reaching out.\n\nWe are reviewing Round [Round ID].\n\nPlease let us know if you need any further assistance!\nBest regards.",
        }
    )
    assert any("escalate" in w.lower() for w in money_none_warnings)
    good_warnings = validate_suggested_scenario(
        {
            "title": "Bonus Buy Settlement Confirmed",
            "default_escalated_to": "None",
            "response_template": "Hello, Team,\n\nWe checked Round [Round ID] for Player [Player ID] and confirmed settlement.\n\nBest regards.",
        }
    )
    assert good_warnings == []

    db.close()


def test_ai_learn_dialog_feedback_loop_and_settings_autosave(tmp_path: Path) -> None:
    """End-to-end test: AI Learn approval persists to SQLite, feeds AI Auto-Fill, and settings auto-save."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import time

    from PySide6.QtWidgets import QApplication

    from app.db.models import SheetCaseRow
    from app.services.ai.base import AIProvider, AIRequest, AIResponse
    from app.services.sheet_learning import sync_snapshot_to_knowledge_db
    from app.services.sheet_sync import SheetSnapshot
    from app.ui.main_window import MainWindow
    from app.ui.widgets.ai_extract_dialog import AIExtractDialog
    from app.ui.widgets.ai_learn_dialog import AILearnDialog

    captured_requests: list[AIRequest] = []

    class _FeedbackFakeAI(AIProvider):
        def is_available(self) -> bool:
            return True

        def run(self, request: AIRequest) -> AIResponse:
            captured_requests.append(request)
            if request.task == "sheet_learning":
                return AIResponse(
                    ok=True,
                    text="{}",
                    duration_seconds=0.5,
                    structured_output={
                        "executive_summary": "Detected recurring Bonus Buy delay pattern and missing evidence reviewer pitfalls.",
                        "new_scenarios": [
                            {
                                "code": "RND-BONUS-DELAY",
                                "title": "Bonus Buy Settlement Delay",
                                "category": "Round",
                                "default_case_state": "Closed",
                                "default_actions_taken": "Solved by me",
                                "default_escalated_to": "None",
                                "default_where_sits": "Provider",
                                "default_provider": "Pragmatic",
                                "default_issue_summary": "Bonus Buy settlement delayed",
                                "default_reasoning": "Verified settlement completed normally in Backoffice.",
                                "response_template": "Hello, Team,\n\nWe verified Round [Round ID] for Player [Player ID] and confirmed settlement.\n\nBest regards.",
                                "runbook_tip": "Attach clean operator-side round summary screenshot without provider logs.",
                                "is_money_related": False,
                                "evidence_count": 3,
                                "rationale": "Appeared 3 times in recent Live shifts.",
                            }
                        ],
                        "scenario_improvements": [
                            {
                                "target_code": "RND-DETAILS",
                                "target_title": "Round Details & Hand History Delivery",
                                "suggested_runbook_tip": "Always attach redacted round history evidence to avoid Missing evidence reviewer flags.",
                                "suggested_reasoning_improvement": "",
                                "suggested_template_improvement": "",
                                "rationale": "Top reviewer failure was Missing evidence.",
                            }
                        ],
                        "learned_rules": [
                            {
                                "title": "Always Confirm Evidence Attachment",
                                "category": "QA",
                                "rule_text": "Verify operator-safe Backoffice evidence is attached before closing tickets.",
                                "source_summary": "Derived from Missing evidence reviewer check.",
                            }
                        ],
                        "suggested_operators": ["FreshOperator"],
                        "suggested_providers": ["Hacksaw"],
                    },
                    raw_metadata={"cli": "agy"},
                )
            return AIResponse(
                ok=True,
                text="{}",
                duration_seconds=0.2,
                structured_output={
                    "ticket_id": "Teams - FreshOperator",
                    "operator_name": "FreshOperator",
                    "provider": "Pragmatic",
                    "player_id": "5510",
                    "round_id": "BB-44",
                    "game_name": "Gates of Olympus",
                    "amount_eur": "",
                    "money_involved": "",
                    "operator_msg_time": "22:10",
                    "issue_summary": "Bonus Buy settlement delayed",
                    "suggested_scenario_code": "RND-BONUS-DELAY",
                    "case_state": "",
                    "actions_taken": "",
                    "escalated_to": "None",
                    "where_issue_sits": "",
                    "reasoning": "",
                    "conclusion_draft": "",
                    "next_action": "",
                    "confidence_note": "Matched newly learned Bonus Buy scenario.",
                },
                raw_metadata={"cli": "agy"},
            )

    app = QApplication.instance() or QApplication([])
    db_path = tmp_path / "feedback_loop.db"
    db = Database(db_path)
    db.seed_if_empty(get_initial_scenarios())
    # Point watch dir at an empty temp folder so workspace sheet_sync doesn't interfere
    empty_watch = tmp_path / "empty_watch"
    empty_watch.mkdir()
    s = db.load_settings()
    s.sheet_watch_dir = str(empty_watch)
    db.save_settings(s)

    # Index 1 approved case into SQLite sheet_knowledge
    sync_snapshot_to_knowledge_db(
        db,
        SheetSnapshot(
            source_path=tmp_path / "sheet.csv",
            source_label="sheet.csv",
            rows=[
                SheetCaseRow(
                    excel_row_number=5,
                    case=CaseRecord(
                        shift_date="17/12/2026",
                        ticket_id="Teams - FreshOperator",
                        case_type="Live",
                        case_state="Closed",
                        operator_name="FreshOperator",
                        provider="Pragmatic",
                        issue_summary="Bonus Buy settlement delayed on Gates of Olympus",
                        actions_taken="Solved by me",
                        reasoning="Confirmed bonus buy settled normally.",
                        conclusion="Hello, Team,\n\nConfirmed settlement.\n\nBest regards.",
                    ),
                    reviewer_result="Pass",
                )
            ],
        ),
    )

    win = MainWindow(db)
    fake = _FeedbackFakeAI()
    win._ai_provider_override = fake
    win.show()
    app.processEvents()

    # 1. Run AILearnDialog and approve all suggestions
    learn_dlg = AILearnDialog(
        db,
        win.settings,
        source_label="sheet.csv",
        theme="dark",
        provider_override=fake,
        parent=win,
    )
    learn_dlg.start_analysis()
    deadline = time.monotonic() + 5.0
    while learn_dlg.ai_result is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert learn_dlg.ai_result is not None
    assert learn_dlg.apply_btn.isEnabled()
    learn_dlg.apply_selected()
    assert learn_dlg.applied_run is not None
    assert learn_dlg.applied_run.new_scenarios_applied == 1
    assert learn_dlg.applied_run.updated_scenarios_applied == 1
    assert learn_dlg.applied_run.rules_applied == 1
    assert learn_dlg.applied_run.lookups_applied == 2
    learn_dlg.close()

    # Verify DB persisted everything permanently
    learned_sc = db.get_scenario_by_code("RND-BONUS-DELAY")
    assert learned_sc is not None
    assert learned_sc.default_escalated_to == ""
    assert "Missing evidence" in (db.get_scenario_by_code("RND-DETAILS").runbook_tip)
    assert len(db.list_learned_rules(active_only=True)) == 1
    assert "FreshOperator" in db.list_lookup_items("operator")
    assert "Hacksaw" in db.list_lookup_items("provider")
    assert db.count_knowledge_cases(only_unanalyzed=True) == 0

    # 2. Verify AI Auto-Fill automatically injects similar approved sheet case + active learned QA rule!
    extract_dlg = AIExtractDialog(
        win.settings,
        db.list_scenarios(),
        db.list_lookup_items("operator"),
        db.list_lookup_items("provider"),
        db=db,
        theme="dark",
        provider_override=fake,
        parent=win,
    )
    extract_dlg.input_edit.setPlainText(
        "FreshOperator: Gates of Olympus bonus buy settlement delayed for player 5510"
    )
    extract_dlg.start_extraction()
    deadline = time.monotonic() + 5.0
    while extract_dlg.extracted_data is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert extract_dlg.extracted_data is not None
    assert extract_dlg.extracted_data["escalated_to"] == ""
    extract_dlg.close()

    extract_reqs = [r for r in captured_requests if r.task == "extract_ticket_fields"]
    assert len(extract_reqs) == 1
    assert "Always Confirm Evidence Attachment" in extract_reqs[0].system_prompt
    assert "Similar Approved Historical Cases" in extract_reqs[0].system_prompt
    assert "FreshOperator" in extract_reqs[0].system_prompt

    # 3. Verify Settings auto-save permanently on change (without even clicking Save button!)
    win.switch_page(3)
    app.processEvents()
    win.scenarios_view.prof_clip_mode.setCurrentIndex(1)  # tsv_single_line
    win.scenarios_view.prof_inc_opt.setChecked(True)
    win.scenarios_view.ai_sheet_memory_chk.setChecked(False)
    win.scenarios_view.ai_cli_input.setText("agy --model gemini-4-carbon-medium")
    win.scenarios_view.ai_cli_input.editingFinished.emit()
    app.processEvents()

    win.close()
    db.close()

    # Reopen a fresh Database connection to prove every change is fixed on disk
    db2 = Database(db_path)
    reloaded = db2.load_settings()
    assert reloaded.clipboard_mode == "tsv_single_line"
    assert reloaded.include_optional_on_copy is True
    assert reloaded.ai_use_sheet_memory is False
    assert reloaded.ai_cli_command == "agy --model gemini-4-carbon-medium"
    assert db2.get_scenario_by_code("RND-BONUS-DELAY") is not None
    assert len(db2.list_learned_rules()) == 1
    assert len(db2.list_feedback_runs()) == 1
    db2.close()


def test_excel_graph_encoding_errors_and_live_sync_flow(tmp_path: Path) -> None:
    """Verify Microsoft Graph sharing URL encoding, error diagnostics, and live OAuth sync into UI + SQLite."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import time

    from PySide6.QtWidgets import QApplication

    from app.services.excel_graph import (
        RemoteFetchResult,
        ResolvedDriveItem,
        encode_sharing_url,
        format_auth_error,
        format_graph_http_error,
        normalize_authority,
    )
    from app.services.sheet_sync import SheetSnapshot, _parse_matrix
    from app.ui.main_window import MainWindow

    # 1. Graph shareId base64url encoding matches Microsoft Graph specification
    url = "https://company.sharepoint.com/:x:/r/sites/ops/Backlog%20Cases.xlsx"
    encoded = encode_sharing_url(url)
    assert encoded.startswith("u!")
    assert "=" not in encoded and "/" not in encoded and "+" not in encoded
    assert normalize_authority("organizations") == "https://login.microsoftonline.com/organizations"

    # 2. Corporate Entra ID admin consent & HTTP errors produce clear actionable messages
    consent_msg = format_auth_error("access_denied", "AADSTS90094: Admin approval required")
    assert "admin approval" in consent_msg.lower()
    assert "401" in format_graph_http_error(401, {"error": {"code": "InvalidAuthenticationToken"}})
    assert "403" in format_graph_http_error(403, {"error": {"code": "accessDenied"}})

    # 3. End-to-end headless UI flow with mock GraphBackend (sign-in -> live sync -> incremental update -> sign-out)
    headers = [
        "Shift Date", "Case Date", "Shift", "Team member", "Ticket ID", "Type",
        "Case State", "Operator / Customer", "Issue summary (what was reported)",
        "Actions taken", "Reasoning (why you concluded this)",
        "Conclusion (reply sent or proposed)", "Escalated to",
        "Recorded in ticket and / or handover?",
        "Current ticket situation (Live + In Progress / Pending)",
        "Estimated resolution time",
    ]
    base_rows = [
        headers,
        [
            "18/12/2026", "18/12/2026", "19:00-03:00", "Murilo Santos", "Teams - TechBridge",
            "Live", "Pending", "TechBridge", "Round Check Live", "Waiting on provider",
            "Escalated to Evolution", "Hello, Team.", "Evolution", "Yes",
            "Operator (21:10) > Team > Provider (21:15)", "",
        ],
    ]

    class _FakeGraphBackend:
        def __init__(self) -> None:
            self.signed_in_email = ""
            self.matrix = list(base_rows)
            self.fetch_count = 0

        def get_cached_account_email(self, client_id: str, tenant_id: str) -> str:
            return self.signed_in_email

        def sign_in_interactive(self, client_id: str, tenant_id: str) -> tuple[str, str]:
            assert client_id == "11111111-2222-3333-4444-555555555555"
            self.signed_in_email = "murilo@company.com"
            return "fake-token-123", self.signed_in_email

        def acquire_token_silent(self, client_id: str, tenant_id: str) -> tuple[str, str]:
            if not self.signed_in_email:
                raise RuntimeError("Not signed in")
            return "fake-token-123", self.signed_in_email

        def sign_out(self, client_id: str, tenant_id: str) -> None:
            self.signed_in_email = ""

        def fetch_sheet_snapshot(
            self,
            access_token: str,
            share_url: str,
            *,
            preferred_sheet_name: str = "",
            cached_item: ResolvedDriveItem | None = None,
            last_content_hash: str = "",
        ) -> RemoteFetchResult:
            self.fetch_count += 1
            rows = _parse_matrix(self.matrix)
            content_hash = f"hash-v{len(self.matrix)}"
            return RemoteFetchResult(
                snapshot=SheetSnapshot(
                    source_path=None,
                    source_label="Excel Online: Backlog Cases.xlsx (Case Log)",
                    loaded_at="01:45:00",
                    rows=rows,
                    is_remote=True,
                ),
                content_hash=content_hash,
                worksheet_name="Case Log",
                changed=(content_hash != last_content_hash),
                item=ResolvedDriveItem(
                    drive_id="drv-1", item_id="itm-1", name="Backlog Cases.xlsx"
                ),
            )

    app = QApplication.instance() or QApplication([])
    db_path = tmp_path / "excel_live.db"
    db = Database(db_path)
    db.seed_if_empty(get_initial_scenarios())
    empty_watch = tmp_path / "empty_watch"
    empty_watch.mkdir()
    st = db.load_settings()
    st.sheet_watch_dir = str(empty_watch)
    db.save_settings(st)

    backend = _FakeGraphBackend()
    win = MainWindow(db, graph_backend=backend)
    win.show()
    app.processEvents()

    # Excel Online UI must be hidden & inaccessible by default while implementation stays intact
    assert not win.scenarios_view.tabs.isTabVisible(win.scenarios_view._excel_tab_index)
    assert not win.scenarios_view.tabs.isTabEnabled(win.scenarios_view._excel_tab_index)
    assert win.shift_queue_view.excel_live_btn.isHidden()

    # Exercise the underlying preserved Excel Online settings & service implementation directly
    win.switch_page(3)
    win.scenarios_view.excel_client_id_input.setText("11111111-2222-3333-4444-555555555555")
    win.scenarios_view.excel_client_id_input.editingFinished.emit()
    win.scenarios_view.excel_url_input.setText(url)
    win.scenarios_view.excel_url_input.editingFinished.emit()
    win.scenarios_view.excel_interval_combo.setCurrentIndex(0)  # 15s
    app.processEvents()

    # Sign in -> automatically triggers initial read-only sync from Excel Online!
    win.scenarios_view._on_excel_signin_clicked()
    deadline = time.monotonic() + 5.0
    while db.count_knowledge_cases() < 1 and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert win.excel_graph.is_connected
    assert win.excel_graph.account_email == "murilo@company.com"
    assert win.excel_graph.is_polling
    assert db.count_knowledge_cases() == 1
    assert db.count_knowledge_cases(only_unanalyzed=True) == 1
    assert win.shift_queue_view.excel_live_btn.isHidden()
    assert "AI Learn (1 new)" in win.shift_queue_view.ai_learn_btn.text()

    # Simulate colleague adding a 2nd row live in Excel Online -> next poll picks it up automatically!
    backend.matrix.append(
        [
            "18/12/2026", "18/12/2026", "19:00-03:00", "Bernardo Peixoto", "P-7777",
            "Live", "Closed", "HOCO", "Game Launch Resolved", "Solved by me",
            "Confirmed game loads", "Hello, Team.", "", "Yes",
            "Operator (22:00) > Team > Resolved (22:05)", "",
        ]
    )
    win.excel_graph.sync_now(manual=False)
    deadline = time.monotonic() + 5.0
    while db.count_knowledge_cases() < 2 and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert db.count_knowledge_cases() == 2
    assert "AI Learn (2 new)" in win.shift_queue_view.ai_learn_btn.text()

    # Sign out clears connection & stops polling
    win._on_excel_sign_out_requested()
    app.processEvents()
    assert not win.excel_graph.is_connected
    assert not win.excel_graph.is_polling
    assert win.shift_queue_view.excel_live_btn.isHidden()

    win.close()
    db.close()

    # Verify Excel Online settings persisted cleanly in SQLite across restart
    db2 = Database(db_path)
    s2 = db2.load_settings()
    assert s2.excel_client_id == "11111111-2222-3333-4444-555555555555"
    assert s2.excel_share_url == url
    assert s2.excel_poll_interval_sec == 15
    assert db2.count_knowledge_cases() == 2
    db2.close()


def test_update_scanner_semver_checksums_and_tar_safety(tmp_path: Path) -> None:
    """Verify semver parsing, platform asset selection, SHA-256 verification, and tar-slip defense."""
    import tarfile

    from app.services.updater import (
        check_for_updates,
        compute_file_sha256,
        is_newer_version,
        parse_sha256sums,
        safe_extract_tar_gz,
        select_platform_asset,
        verify_file_sha256,
    )

    assert is_newer_version("v0.3.1", "0.3.0")
    assert is_newer_version("0.10.0", "0.3.0")
    assert is_newer_version("0.4.0", "0.4.0-rc1")
    assert not is_newer_version("v0.3.0", "0.3.0")
    assert not is_newer_version("0.2.9", "0.3.0")
    assert not is_newer_version("", "0.3.0")

    assets = [
        {
            "name": "GV-Support-Desk-v0.4.0-linux-x64.tar.gz",
            "browser_download_url": "https://example.invalid/linux.tar.gz",
            "size": 52_000_000,
        },
        {
            "name": "GV-Support-Desk-v0.4.0-windows-x64.exe",
            "browser_download_url": "https://example.invalid/win.exe",
            "size": 58_000_000,
        },
        {
            "name": "SHA256SUMS.txt",
            "browser_download_url": "https://example.invalid/SHA256SUMS.txt",
            "size": 256,
        },
    ]
    lin_asset, lin_sums = select_platform_asset(assets, platform="linux")
    assert lin_asset is not None and lin_asset.name.endswith("linux-x64.tar.gz")
    assert lin_sums.endswith("SHA256SUMS.txt")

    win_asset, win_sums = select_platform_asset(assets, platform="win32")
    assert win_asset is not None and win_asset.name.endswith("windows-x64.exe")
    assert win_sums.endswith("SHA256SUMS.txt")

    sample = tmp_path / "payload.bin"
    sample.write_bytes(b"gv-support-desk-release-binary")
    digest = compute_file_sha256(sample)
    sums = parse_sha256sums(f"{digest}  *payload.bin\n# comment\ninvalid line\n")
    assert sums == {"payload.bin": digest}
    assert verify_file_sha256(sample, digest)
    assert not verify_file_sha256(sample, "0" * 64)

    # Path traversal archive must be rejected
    evil_tar = tmp_path / "evil.tar.gz"
    with tarfile.open(evil_tar, "w:gz") as tf:
        info = tarfile.TarInfo(name="../../escaped.txt")
        data = b"nope"
        info.size = len(data)
        import io

        tf.addfile(info, io.BytesIO(data))
    try:
        safe_extract_tar_gz(evil_tar, tmp_path / "out")
        raise AssertionError("safe_extract_tar_gz should reject path traversal")
    except ValueError as exc:
        assert "Unsafe" in str(exc)

    # Mocked GitHub Releases payload check
    release_payload = {
        "tag_name": "v0.4.0",
        "name": "v0.4.0 — Direct Install & Auto-Update",
        "html_url": "https://github.com/Hosz/gv-automation/releases/tag/v0.4.0",
        "published_at": "2026-12-24T05:00:00Z",
        "body": "- Auto update scanner\n- Direct PC installation",
        "assets": assets,
    }
    info_new = check_for_updates(
        current_version="0.3.0",
        platform="linux",
        fetcher=lambda _u, _t: release_payload,
    )
    assert info_new.ok
    assert info_new.update_available
    assert info_new.latest_version == "0.4.0"
    assert info_new.published_at == "2026-12-24"
    assert info_new.asset is not None

    info_same = check_for_updates(
        current_version="0.4.0",
        platform="linux",
        fetcher=lambda _u, _t: release_payload,
    )
    assert info_same.ok and not info_same.update_available

    def _offline(_u: str, _t: int) -> dict:
        import requests as _req

        raise _req.ConnectionError("offline")

    info_err = check_for_updates(current_version="0.3.0", fetcher=_offline)
    assert not info_err.ok and "offline" in info_err.error.lower()


def test_direct_pc_installer_linux_and_windows_roundtrip(tmp_path: Path) -> None:
    """Verify isolated Linux and Windows direct PC install/uninstall while preserving user data."""
    from app.services.app_installer import (
        get_install_paths,
        get_install_status,
        install_app,
        uninstall_app,
    )

    # 1. Linux standalone binary install + uninstall
    lin_home = tmp_path / "linux_home"
    lin_desk = lin_home / "Desktop"
    lin_desk.mkdir(parents=True)
    lin_paths = get_install_paths(
        platform="linux",
        home=lin_home,
        xdg_data_home=lin_home / ".local" / "share",
        xdg_bin_home=lin_home / ".local" / "bin",
        desktop_dir=lin_desk,
    )
    user_db = lin_home / ".local" / "share" / "gv-support-desk" / "gv_support.db"
    user_db.parent.mkdir(parents=True, exist_ok=True)
    user_db.write_text("KEEP_USER_DATA", encoding="utf-8")

    fake_bin = tmp_path / "gv-support-desk"
    fake_bin.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")

    assert not get_install_status(paths=lin_paths).installed
    res_lin = install_app(
        create_desktop_shortcut=True,
        source_binary=fake_bin,
        paths=lin_paths,
        refresh_caches=False,
    )
    assert res_lin.ok
    assert res_lin.status is not None
    assert res_lin.status.installed and res_lin.status.mode == "standalone"
    assert res_lin.status.desktop_shortcut_exists
    assert lin_paths.executable_path.is_file()
    assert lin_paths.launcher_path.is_file()
    assert lin_paths.menu_shortcut_path.is_file()
    assert lin_paths.desktop_shortcut_path.is_file()
    assert lin_paths.icon_svg_path is not None and lin_paths.icon_svg_path.is_file()
    assert lin_paths.icon_png_path is not None and lin_paths.icon_png_path.is_file()

    un_lin = uninstall_app(paths=lin_paths, refresh_caches=False)
    assert un_lin.ok
    assert not get_install_status(paths=lin_paths).installed
    assert not lin_paths.executable_path.exists()
    assert not lin_paths.menu_shortcut_path.exists()
    assert user_db.read_text(encoding="utf-8") == "KEEP_USER_DATA"

    # 2. Linux local source-venv install
    res_src = install_app(
        create_desktop_shortcut=False,
        source_binary=None,
        paths=lin_paths,
        is_frozen=False,
        refresh_caches=False,
    )
    assert res_src.ok
    assert res_src.status is not None and res_src.status.mode == "source-venv"
    assert "-m app.main" in lin_paths.launcher_path.read_text(encoding="utf-8")

    # 3. Windows standalone .exe install + uninstall (simulated paths)
    win_home = tmp_path / "win_home"
    win_paths = get_install_paths(
        platform="win32",
        home=win_home,
        local_appdata=win_home / "AppData" / "Local",
        appdata=win_home / "AppData" / "Roaming",
        desktop_dir=win_home / "Desktop",
    )
    win_db = win_home / "AppData" / "Local" / "GVSupportDesk" / "gv_support.db"
    win_db.parent.mkdir(parents=True, exist_ok=True)
    win_db.write_text("KEEP_WIN_DB", encoding="utf-8")

    fake_exe = tmp_path / "GVSupportDesk.exe"
    fake_exe.write_bytes(b"MZ_FAKE_PE")
    res_win = install_app(
        create_desktop_shortcut=True,
        source_binary=fake_exe,
        paths=win_paths,
        refresh_caches=False,
    )
    assert res_win.ok
    assert res_win.status is not None and res_win.status.mode == "standalone"
    assert win_paths.executable_path.is_file()
    assert win_paths.icon_ico_path is not None and win_paths.icon_ico_path.is_file()
    assert win_paths.menu_shortcut_path.is_file()
    assert win_paths.desktop_shortcut_path.is_file()

    un_win = uninstall_app(paths=win_paths, refresh_caches=False)
    assert un_win.ok
    assert not win_paths.executable_path.exists()
    assert win_db.read_text(encoding="utf-8") == "KEEP_WIN_DB"


def test_self_updater_download_verify_and_ui_flow(tmp_path: Path) -> None:
    """End-to-end test: startup update scan, SHA-256 verification, UpdateDialog install & settings persistence."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import shutil
    import tarfile
    import time

    from PySide6.QtWidgets import QApplication

    from app.services.app_installer import get_install_paths, get_install_status
    from app.services.updater import (
        UpdateInfo,
        compute_file_sha256,
        download_and_apply_update,
    )
    from app.ui.icons import APP_ICON_PNG, APP_ICON_SVG
    from app.ui.main_window import MainWindow
    from app.ui.widgets.update_dialog import UpdateDialog

    # Build a real release .tar.gz archive + real SHA256SUMS.txt
    pkg_dir = tmp_path / "gv-support-desk-v9.9.0-linux-x64"
    pkg_dir.mkdir()
    (pkg_dir / "gv-support-desk").write_text("#!/bin/sh\necho v9.9.0\n", encoding="utf-8")
    shutil.copy2(APP_ICON_SVG, pkg_dir / "app-icon.svg")
    shutil.copy2(APP_ICON_PNG, pkg_dir / "app-icon.png")
    archive_name = "GV-Support-Desk-v9.9.0-linux-x64.tar.gz"
    archive_path = tmp_path / archive_name
    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(pkg_dir, arcname=pkg_dir.name)
    valid_sha = compute_file_sha256(archive_path)

    fake_release = {
        "tag_name": "v9.9.0",
        "name": "v9.9.0",
        "html_url": "https://github.com/Hosz/gv-automation/releases/tag/v9.9.0",
        "published_at": "2026-12-24T05:00:00Z",
        "body": "### What's New\n- Direct PC installer\n- Auto update scanner",
        "assets": [
            {
                "name": archive_name,
                "browser_download_url": "https://example.invalid/" + archive_name,
                "size": archive_path.stat().st_size,
            },
            {
                "name": "SHA256SUMS.txt",
                "browser_download_url": "https://example.invalid/SHA256SUMS.txt",
                "size": 120,
            },
        ],
    }

    def _fake_download(_url: str, dest: Path, cb) -> None:
        shutil.copy2(archive_path, dest)
        if cb is not None:
            sz = archive_path.stat().st_size
            cb(sz, sz)

    iso_home = tmp_path / "iso_home"
    iso_desk = iso_home / "Desktop"
    iso_desk.mkdir(parents=True)
    iso_paths = get_install_paths(
        platform="linux",
        home=iso_home,
        xdg_data_home=iso_home / ".local" / "share",
        xdg_bin_home=iso_home / ".local" / "bin",
        desktop_dir=iso_desk,
    )

    # 1. Corrupted SHA-256 must abort safely without touching install dir
    bad_res = download_and_apply_update(
        UpdateInfo(
            current_version="0.3.0",
            latest_version="9.9.0",
            tag_name="v9.9.0",
            update_available=True,
            asset=__import__("app.services.updater", fromlist=["ReleaseAsset"]).ReleaseAsset(
                name=archive_name,
                download_url="https://example.invalid/" + archive_name,
                size_bytes=archive_path.stat().st_size,
            ),
            checksums_url="https://example.invalid/SHA256SUMS.txt",
        ),
        downloader=_fake_download,
        text_fetcher=lambda _u, _t: f"{'0' * 64}  {archive_name}\n",
        paths=iso_paths,
        refresh_caches=False,
    )
    assert not bad_res.ok and "SHA-256" in bad_res.message
    assert not iso_paths.executable_path.exists()

    # 2. Headless MainWindow startup update scan + UpdateDialog 1-click install + settings save
    app = QApplication.instance() or QApplication([])
    db_path = tmp_path / "updater_ui.db"
    db = Database(db_path)
    db.seed_if_empty(get_initial_scenarios())
    empty_watch = tmp_path / "empty_watch"
    empty_watch.mkdir()
    s = db.load_settings()
    s.sheet_watch_dir = str(empty_watch)
    db.save_settings(s)

    win = MainWindow(
        db,
        check_updates_on_startup=True,
        update_fetcher=lambda _u, _t: fake_release,
        update_downloader=_fake_download,
        update_text_fetcher=lambda _u, _t: f"{valid_sha}  {archive_name}\n",
        install_paths=iso_paths,
    )
    win.show()

    deadline = time.monotonic() + 5.0
    while win._latest_update_info is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert win._latest_update_info is not None
    assert win._latest_update_info.update_available
    assert "9.9.0" in win.update_pill_btn.text()
    assert "9.9.0" in win.scenarios_view.update_status_badge.text()

    # Run UpdateDialog download + SHA-256 verify + standalone install into iso_paths
    dlg = UpdateDialog(
        initial_info=win._latest_update_info,
        theme="dark",
        downloader=_fake_download,
        text_fetcher=lambda _u, _t: f"{valid_sha}  {archive_name}\n",
        install_paths=iso_paths,
        refresh_caches=False,
        parent=win,
    )
    dlg.show()
    app.processEvents()
    dlg.desktop_chk.setChecked(True)
    dlg.start_install()
    deadline = time.monotonic() + 5.0
    while dlg.apply_result is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)

    assert dlg.apply_result is not None and dlg.apply_result.ok
    assert not dlg.relaunch_btn.isHidden()
    assert dlg.install_btn.isHidden()
    st = get_install_status(paths=iso_paths)
    assert st.installed and st.mode == "standalone"
    assert iso_paths.executable_path.is_file()
    assert iso_paths.desktop_shortcut_path.is_file()
    dlg.close()

    # Toggle auto-check off + skip version -> persists permanently to SQLite
    win.scenarios_view.open_app_updates_tab()
    win.scenarios_view.auto_update_chk.setChecked(False)
    win._on_update_version_skipped("9.9.0")
    app.processEvents()

    # Direct uninstall from UI removes app files cleanly
    win._on_uninstall_app_requested()
    assert not get_install_status(paths=iso_paths).installed

    win.close()
    db.close()

    db2 = Database(db_path)
    s2 = db2.load_settings()
    assert s2.auto_check_updates is False
    assert s2.skipped_update_version == "9.9.0"
    db2.close()







