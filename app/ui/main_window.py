"""Main Application Window: Fixed Left Navigation Shell + 4 Stacked Views + Global Shortcuts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config import (
    APP_NAME,
    APP_SUBTITLE,
    APP_VERSION,
    DEFAULT_WATCH_DIR,
    EXCEL_ONLINE_UI_ENABLED,
    GITHUB_REPO,
)
from app.db.database import Database
from app.db.models import AppSettings, SheetCaseRow
from app.services.ai.base import AIProvider
from app.services.app_installer import (
    InstallPaths,
    get_install_status,
    install_app,
    launch_installed_app,
    uninstall_app,
)
from app.services.clipboard_excel import copy_plain_text
from app.services.excel_graph import ExcelGraphService, GraphBackend
from app.services.sheet_learning import sync_snapshot_to_knowledge_db
from app.services.sheet_sync import SheetFolderWatcher, SheetSnapshot
from app.services.template_engine import now_brt, now_utc
from app.services.updater import UpdateCheckWorker, UpdateInfo
from app.ui.icons import make_app_icon, make_app_icon_pixmap, make_icon
from app.ui.motion import (
    animate_fade_in,
    install_tactile_feedback,
    pulse_widget,
    trigger_button_pulse,
)
from app.ui.theme import build_stylesheet, get_tokens
from app.ui.views.quick_case_view import QuickCaseView
from app.ui.views.scenarios_settings_view import ScenariosSettingsView
from app.ui.views.shift_queue_view import ShiftQueueView
from app.ui.views.triage_guide_view import TriageGuideView
from app.ui.widgets.ai_learn_dialog import AILearnDialog
from app.ui.widgets.toast import ToastBanner
from app.ui.widgets.update_dialog import UpdateDialog


class MainWindow(QMainWindow):
    """GV Support Desk main desktop shell matching Stitch 'GV Ops Dark' layout."""

    def __init__(
        self,
        db: Database,
        *,
        graph_backend: GraphBackend | None = None,
        check_updates_on_startup: bool = True,
        update_fetcher: Callable[[str, int], dict[str, Any]] | None = None,
        update_downloader: Callable[[str, Path, Callable[[int, int], None] | None], None] | None = None,
        update_text_fetcher: Callable[[str, int], str] | None = None,
        install_paths: InstallPaths | None = None,
    ) -> None:
        super().__init__()
        self.db = db
        self.settings: AppSettings = self.db.load_settings()

        self.setWindowTitle(f"{APP_NAME} — {APP_SUBTITLE}")
        self.setWindowIcon(make_app_icon())
        self.resize(1340, 860)
        self.setMinimumSize(800, 600)

        install_tactile_feedback()
        self._ui_ready = False
        self._last_open_cnt: int | None = None
        self._clock_pulse_on = True
        self._ai_provider_override: AIProvider | None = None
        self._update_fetcher = update_fetcher
        self._update_downloader = update_downloader
        self._update_text_fetcher = update_text_fetcher
        self._install_paths = install_paths
        self._update_check_worker: UpdateCheckWorker | None = None
        self._latest_update_info: UpdateInfo | None = None
        self._update_manual_pending = False

        self._build_ui()
        self._setup_shortcuts()
        self._apply_theme(self.settings.theme)
        self._update_clocks()
        self._refresh_open_badge()
        self._ui_ready = True

        # Start read-only Watch Folder sync (default ./sheet_sync)
        self._sheet_initial_loaded = False
        watch_path = Path(self.settings.sheet_watch_dir or str(DEFAULT_WATCH_DIR))
        self.sheet_watcher = SheetFolderWatcher(watch_path, self)
        self.sheet_watcher.snapshotUpdated.connect(self._on_sheet_snapshot_updated)
        self._on_sheet_snapshot_updated(self.sheet_watcher.snapshot)
        self._sheet_initial_loaded = True

        # Microsoft Graph Read-Only Excel Online Live Sync service
        self.excel_graph = ExcelGraphService(self.settings, backend=graph_backend, parent=self)
        self.excel_graph.authStateChanged.connect(self._on_excel_auth_changed)
        self.excel_graph.syncStarted.connect(self._on_excel_sync_started)
        self.excel_graph.snapshotReady.connect(self._on_excel_snapshot_ready)
        self.excel_graph.syncError.connect(self._on_excel_sync_error)
        self._sync_excel_ui_state()
        if EXCEL_ONLINE_UI_ENABLED and self.excel_graph.is_connected and self.excel_graph.is_configured():
            QTimer.singleShot(400, lambda: self.excel_graph.sync_now(manual=False))

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_clocks)
        self._clock_timer.start(1000)

        self.scenarios_view.refresh_install_status(get_install_status(paths=self._install_paths))
        if (
            check_updates_on_startup
            and self.settings.auto_check_updates
            and (self._update_fetcher is not None or os.environ.get("QT_QPA_PLATFORM") != "offscreen")
        ):
            delay_ms = 50 if self._update_fetcher is not None else 2500
            QTimer.singleShot(delay_ms, lambda: self.check_for_updates_now(manual=False))

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Fixed Left Navigation Sidebar (204px) ──
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(204)
        self.sidebar = sidebar
        sb_l = QVBoxLayout(sidebar)
        sb_l.setContentsMargins(10, 14, 10, 12)
        sb_l.setSpacing(6)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        self.brand_icon_lbl = QLabel()
        self.brand_icon_lbl.setFixedSize(34, 34)
        self.brand_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_icon_lbl.setStyleSheet("background: transparent; border: none;")
        self.brand_icon_lbl.setPixmap(make_app_icon_pixmap(34))
        brand_txt = QVBoxLayout()
        brand_txt.setSpacing(0)
        b_title = QLabel(APP_NAME)
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel(APP_SUBTITLE)
        b_sub.setObjectName("BrandSub")
        brand_txt.addWidget(b_title)
        brand_txt.addWidget(b_sub)
        brand_row.addWidget(self.brand_icon_lbl)
        brand_row.addLayout(brand_txt, 1)
        sb_l.addLayout(brand_row)
        sb_l.addSpacing(10)

        # Navigation Buttons
        self._nav_buttons: list[tuple[QPushButton, str]] = []
        nav_specs = [
            ("Quick Case", "bolt", 0, "Ctrl+1"),
            ("Triage && Guides", "book", 1, "Ctrl+2"),
            ("Shift Queue", "queue", 2, "Ctrl+3"),
            ("Scenarios && Settings", "sliders", 3, "Ctrl+4"),
        ]
        for label, icon_name, idx, shortcut_hint in nav_specs:
            if idx == 2:
                # Shift Queue row with dynamic open badge
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 0, 0, 0)
                row_l.setSpacing(4)
                btn = QPushButton(f"  {label}")
                btn.setProperty("navItem", True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(f"{label.replace('&&', '&')} ({shortcut_hint})")
                btn.clicked.connect(lambda checked, i=idx: self.switch_page(i))

                self.open_badge_lbl = QLabel("0 open")
                self.open_badge_lbl.setProperty("mono", True)
                self.open_badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.open_badge_lbl.setFixedHeight(20)

                row_l.addWidget(btn, 1)
                row_l.addWidget(self.open_badge_lbl)
                sb_l.addWidget(row_w)
                self._nav_buttons.append((btn, icon_name))
            else:
                btn = QPushButton(f"  {label}")
                btn.setProperty("navItem", True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(f"{label.replace('&&', '&')} ({shortcut_hint})")
                btn.clicked.connect(lambda checked, i=idx: self.switch_page(i))
                sb_l.addWidget(btn)
                self._nav_buttons.append((btn, icon_name))

        sb_l.addStretch()

        # Bottom Pinned Utility Block (Live Click-to-Copy Clocks + Shift Switcher + Dark/Light Toggle)
        self.clock_card = QFrame()
        self.clock_card.setObjectName("ClockCard")
        cc_l = QVBoxLayout(self.clock_card)
        cc_l.setContentsMargins(8, 7, 8, 7)
        cc_l.setSpacing(3)

        cc_hdr = QHBoxLayout()
        cc_hdr.setContentsMargins(4, 0, 4, 2)
        cc_hdr.setSpacing(6)
        self._live_dot = QLabel()
        self._live_dot.setFixedSize(7, 7)
        cc_hdr_lbl = QLabel("LIVE CLOCKS")
        cc_hdr_lbl.setProperty("role", "sectionLabel")
        cc_hdr_lbl.setStyleSheet("font-size: 9.5px; letter-spacing: 0.7px;")
        cc_copy_hint = QLabel("click to copy")
        cc_copy_hint.setProperty("role", "hint")
        cc_copy_hint.setStyleSheet("font-size: 9.5px;")
        cc_hdr.addWidget(self._live_dot)
        cc_hdr.addWidget(cc_hdr_lbl)
        cc_hdr.addStretch()
        cc_hdr.addWidget(cc_copy_hint)
        cc_l.addLayout(cc_hdr)

        self.brt_clock_btn = QPushButton("BRT         00:00")
        self.brt_clock_btn.setProperty("clockRow", True)
        self.brt_clock_btn.setToolTip("Click to copy current BRT timestamp")
        self.brt_clock_btn.clicked.connect(self._copy_brt_clock)

        self.utc_clock_btn = QPushButton("UTC         00:00")
        self.utc_clock_btn.setProperty("clockRow", True)
        self.utc_clock_btn.setProperty("clockTone", "utc")
        self.utc_clock_btn.setToolTip("Click to copy current UTC timestamp (Backoffice)")
        self.utc_clock_btn.clicked.connect(self._copy_utc_clock)

        cc_l.addWidget(self.brt_clock_btn)
        cc_l.addWidget(self.utc_clock_btn)
        sb_l.addWidget(self.clock_card)

        shift_lbl = QLabel("SHIFT")
        shift_lbl.setProperty("role", "sectionLabel")
        sb_l.addWidget(shift_lbl)

        shift_row = QHBoxLayout()
        shift_row.setSpacing(4)
        self._shift_group = QButtonGroup(self)
        self._shift_group.setExclusive(True)
        self.btn_shift_night = QPushButton("19:00-03:00")
        self.btn_shift_night.setCheckable(True)
        self.btn_shift_night.setProperty("chip", True)
        self.btn_shift_other = QPushButton("Other")
        self.btn_shift_other.setCheckable(True)
        self.btn_shift_other.setProperty("chip", True)
        if self.settings.default_shift == "Other":
            self.btn_shift_other.setChecked(True)
        else:
            self.btn_shift_night.setChecked(True)
        self.btn_shift_night.clicked.connect(lambda: self._switch_shift("19:00-03:00"))
        self.btn_shift_other.clicked.connect(lambda: self._switch_shift("Other"))
        self._shift_group.addButton(self.btn_shift_night)
        self._shift_group.addButton(self.btn_shift_other)
        shift_row.addWidget(self.btn_shift_night, 1)
        shift_row.addWidget(self.btn_shift_other)
        sb_l.addLayout(shift_row)

        self.theme_toggle_btn = QPushButton("  Dark Mode")
        self.theme_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_toggle_btn.clicked.connect(self._toggle_theme)
        sb_l.addWidget(self.theme_toggle_btn)

        self.update_pill_btn = QPushButton(f"v{APP_VERSION} · Updates")
        self.update_pill_btn.setProperty("mono", True)
        self.update_pill_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_pill_btn.setToolTip("Check for GV Support Desk updates or install directly on PC")
        self.update_pill_btn.clicked.connect(self._on_sidebar_update_clicked)
        sb_l.addWidget(self.update_pill_btn)

        outer.addWidget(sidebar)

        # ── Main Stacked Views ──
        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(0)
        self.quick_case_view = QuickCaseView(self.db, self.settings)
        self.triage_view = TriageGuideView(self.settings.theme)
        self.shift_queue_view = ShiftQueueView(self.db, self.settings)
        self.scenarios_view = ScenariosSettingsView(self.db, self.settings)

        self.stack.addWidget(self.quick_case_view)
        self.stack.addWidget(self.triage_view)
        self.stack.addWidget(self.shift_queue_view)
        self.stack.addWidget(self.scenarios_view)
        outer.addWidget(self.stack, 1)

        # Wire cross-view signals
        self.quick_case_view.caseSaved.connect(self._on_case_saved)
        self.quick_case_view.toastRequested.connect(self.show_toast)

        self.triage_view.applyScenarioRequested.connect(self._apply_scenario_from_triage)
        self.triage_view.toastRequested.connect(self.show_toast)

        self.shift_queue_view.editCaseRequested.connect(self._edit_case_from_queue)
        self.shift_queue_view.loadSheetRowRequested.connect(self._load_sheet_row_into_quick_case)
        self.shift_queue_view.reloadSheetRequested.connect(self._reload_sheet_manual)
        self.shift_queue_view.syncClipboardRequested.connect(self._sync_sheet_from_clipboard)
        self.shift_queue_view.excelSyncOrConnectRequested.connect(self._on_excel_quick_action)
        self.shift_queue_view.aiLearnRequested.connect(self.open_ai_learn_dialog)
        self.shift_queue_view.queueChanged.connect(self._refresh_open_badge)
        self.shift_queue_view.toastRequested.connect(self.show_toast)

        self.scenarios_view.scenariosUpdated.connect(self.quick_case_view.reload_data)
        self.scenarios_view.settingsUpdated.connect(self._on_settings_updated)
        self.scenarios_view.aiLearnRequested.connect(self.open_ai_learn_dialog)
        self.scenarios_view.checkUpdatesRequested.connect(lambda: self.check_for_updates_now(manual=True))
        self.scenarios_view.openUpdateDialogRequested.connect(self.open_update_dialog)
        self.scenarios_view.installAppRequested.connect(self._on_install_app_requested)
        self.scenarios_view.uninstallAppRequested.connect(self._on_uninstall_app_requested)
        self.scenarios_view.excelSignInRequested.connect(self._on_excel_sign_in_requested)
        self.scenarios_view.excelSignOutRequested.connect(self._on_excel_sign_out_requested)
        self.scenarios_view.excelSyncNowRequested.connect(self._on_excel_sync_now_requested)
        self.scenarios_view.toastRequested.connect(self.show_toast)

        # Floating Toast Overlay
        self.toast = ToastBanner(self)
        self.switch_page(0)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._shortcut_search)
        QShortcut(QKeySequence("Ctrl+Shift+A"), self, activated=self._shortcut_ai_autofill)
        QShortcut(QKeySequence("Ctrl+Shift+L"), self, activated=self.open_ai_learn_dialog)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._shortcut_copy_excel)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self._shortcut_copy_excel)
        QShortcut(QKeySequence("Ctrl+Shift+Return"), self, activated=self._shortcut_copy_followup)
        QShortcut(QKeySequence("Ctrl+Shift+Enter"), self, activated=self._shortcut_copy_followup)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._shortcut_save_case)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self._shortcut_nav(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self._shortcut_nav(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self._shortcut_nav(2))
        QShortcut(QKeySequence("Ctrl+4"), self, activated=lambda: self._shortcut_nav(3))

    # ── Navigation & Events ────────────────────────────────────────────────

    def _shortcut_nav(self, index: int) -> None:
        self.switch_page(index)
        if 0 <= index < len(self._nav_buttons):
            trigger_button_pulse(self._nav_buttons[index][0])

    def switch_page(self, index: int) -> None:
        prev_index = self.stack.currentIndex()
        self.stack.setCurrentIndex(index)
        t = get_tokens(self.settings.theme)
        for i, (btn, icon_name) in enumerate(self._nav_buttons):
            active = i == index
            btn.setProperty("active", "true" if active else "false")
            btn.setIcon(make_icon(icon_name, t["accent"] if active else t["muted"], 15))
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 2:
            self.shift_queue_view.reload()
        if self._ui_ready and prev_index != index:
            cur_widget = self.stack.currentWidget()
            if cur_widget is not None:
                animate_fade_in(cur_widget, duration_ms=130, start_opacity=0.64)

    def _shortcut_search(self) -> None:
        self.switch_page(0)
        self.quick_case_view.focus_scenario_search()

    def _shortcut_ai_autofill(self) -> None:
        self.switch_page(0)
        self.quick_case_view.open_ai_extract_dialog()

    def _shortcut_copy_excel(self) -> None:
        if self.stack.currentIndex() == 0:
            self.quick_case_view.copy_excel_main()

    def _shortcut_copy_followup(self) -> None:
        if self.stack.currentIndex() == 0:
            self.quick_case_view.copy_excel_followup()

    def _shortcut_save_case(self) -> None:
        if self.stack.currentIndex() == 0:
            self.quick_case_view.save_current_case()

    def _apply_scenario_from_triage(self, scenario_code: str) -> None:
        self.switch_page(0)
        if self.quick_case_view.apply_scenario_by_code(scenario_code):
            self.show_toast(f"Applied scenario {scenario_code} to Quick Case.", "ok")
        else:
            self.show_toast(f"Scenario {scenario_code} not found.", "warn")

    def _edit_case_from_queue(self, case_id: int) -> None:
        case = self.db.get_case(case_id)
        if case:
            self.quick_case_view.load_case_for_edit(case)
            self.switch_page(0)
            self.show_toast(f"Loaded Case #{case_id} for editing.", "ok")

    def _load_sheet_row_into_quick_case(self, sheet_row: SheetCaseRow) -> None:
        self.quick_case_view.load_sheet_row(sheet_row)
        self.switch_page(0)
        self.show_toast(
            f"Loaded Sheet Row #{sheet_row.excel_row_number} into Quick Case (read-only copy).",
            "ok",
        )

    def _reload_sheet_manual(self) -> None:
        snap = self.sheet_watcher.reload_now()
        if snap.error:
            self.show_toast(snap.error, "error")
        elif snap.rows:
            self.show_toast(
                f"Reloaded {snap.source_label}: {len(snap.rows)} rows ({len(snap.open_rows())} open).",
                "ok",
            )
        else:
            self.show_toast(
                f"No .xlsx or .csv file found inside {self.sheet_watcher.watch_dir}.", "warn"
            )

    def _sync_sheet_from_clipboard(self, tsv_text: str, html_text: str = "") -> None:
        snap = self.sheet_watcher.load_from_clipboard(tsv_text, html_text=html_text)
        if snap.error:
            self.show_toast(snap.error, "warn")
        else:
            self.show_toast(
                f"Synced {len(snap.rows)} row(s) from Excel Online clipboard!", "ok"
            )

    def _on_sheet_snapshot_updated(self, snapshot: SheetSnapshot) -> None:
        self.shift_queue_view.set_sheet_snapshot(snapshot)
        self.quick_case_view.set_sheet_snapshot(snapshot)
        sync_info = sync_snapshot_to_knowledge_db(self.db, snapshot)
        self.shift_queue_view.set_knowledge_badge(
            sync_info.total_indexed, sync_info.unanalyzed_count
        )
        self.scenarios_view.refresh_knowledge_panel()
        self._refresh_open_badge()
        if self._sheet_initial_loaded and snapshot.rows and not snapshot.error:
            if sync_info.new_or_changed > 0 and self.settings.ai_notify_sheet_learning:
                self.show_toast(
                    f"Synced {snapshot.source_label} (+{sync_info.new_or_changed} new/updated) — press Ctrl+Shift+L for AI Learn.",
                    "ok",
                    duration_ms=4200,
                )
            else:
                self.show_toast(
                    f"Auto-synced {snapshot.source_label} ({len(snapshot.rows)} rows, {len(snapshot.open_rows())} open).",
                    "ok",
                )

    def open_ai_learn_dialog(self) -> None:
        src_label = (
            self.sheet_watcher.snapshot.source_label
            if hasattr(self, "sheet_watcher") and self.sheet_watcher.snapshot.source_label
            else "Backlog Cases"
        )
        dlg = AILearnDialog(
            self.db,
            self.settings,
            source_label=src_label,
            theme=self.settings.theme,
            provider_override=self._ai_provider_override or self.quick_case_view._ai_provider_override,
            parent=self,
        )
        if dlg.exec() and dlg.applied_run is not None:
            run = dlg.applied_run
            self.quick_case_view.reload_data()
            self.scenarios_view.reload()
            self.shift_queue_view.set_knowledge_badge(
                self.db.count_knowledge_cases(),
                self.db.count_knowledge_cases(only_unanalyzed=True),
            )
            parts: list[str] = []
            if run.new_scenarios_applied:
                parts.append(f"+{run.new_scenarios_applied} scenario(s)")
            if run.updated_scenarios_applied:
                parts.append(f"{run.updated_scenarios_applied} refined")
            if run.rules_applied:
                parts.append(f"+{run.rules_applied} QA rule(s)")
            if run.lookups_applied:
                parts.append(f"+{run.lookups_applied} lookup(s)")
            summary = ", ".join(parts) if parts else "batch marked as learned"
            self.show_toast(f"AI Sheet Learning saved permanently: {summary}.", "ok", duration_ms=4000)

    # ── App Updates Scanner & Direct PC Installation ───────────────────────

    def _style_update_pill(self) -> None:
        if not hasattr(self, "update_pill_btn"):
            return
        t = get_tokens(self.settings.theme)
        info = self._latest_update_info
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            self.update_pill_btn.setText("Checking updates...")
            self.update_pill_btn.setStyleSheet(
                f"background-color: {t['control']}; color: {t['muted']}; "
                f"border: 1px solid {t['border']}; border-radius: 5px; "
                "padding: 4px 8px; font-size: 10.5px;"
            )
            return
        if info is not None and info.ok and info.update_available:
            self.update_pill_btn.setText(f"Update v{info.latest_version}")
            self.update_pill_btn.setIcon(make_icon("download", t["amber"], 12))
            self.update_pill_btn.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 5px; "
                "padding: 4px 8px; font-size: 10.5px; font-weight: 600;"
            )
        else:
            self.update_pill_btn.setText(f"v{APP_VERSION} · Updates")
            self.update_pill_btn.setIcon(make_icon("refresh", t["muted"], 11))
            self.update_pill_btn.setStyleSheet(
                f"background-color: transparent; color: {t['hint']}; "
                f"border: 1px solid {t['border']}; border-radius: 5px; "
                "padding: 4px 8px; font-size: 10.5px;"
            )

    def _on_sidebar_update_clicked(self) -> None:
        if self._latest_update_info is not None and self._latest_update_info.ok:
            self.open_update_dialog(allow_reinstall=False)
        else:
            self.open_update_dialog(allow_reinstall=False, force_check=True)

    def check_for_updates_now(self, *, manual: bool = True) -> None:
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            return
        self._update_manual_pending = manual
        self.scenarios_view.set_update_checking(True)
        self._update_check_worker = UpdateCheckWorker(
            current_version=APP_VERSION,
            repo=GITHUB_REPO,
            fetcher=self._update_fetcher,
            parent=self,
        )
        self._update_check_worker.completed.connect(self._on_update_check_done)
        self._style_update_pill()
        self._update_check_worker.start()

    def _on_update_check_done(self, info: UpdateInfo) -> None:
        manual = self._update_manual_pending
        self._update_manual_pending = False
        self._latest_update_info = info
        self.scenarios_view.set_update_info(info)
        self._style_update_pill()

        if not info.ok:
            if manual:
                self.show_toast(info.error, "warn", duration_ms=4200)
            return

        if info.update_available:
            pulse_widget(
                self.update_pill_btn, "amber", self.settings.theme, duration_ms=520, radius=5.0
            )
            skipped = (self.settings.skipped_update_version or "").strip()
            if manual or info.latest_version != skipped:
                self.show_toast(
                    f"Update v{info.latest_version} available! Click 'Update v{info.latest_version}' in the sidebar to install.",
                    "ok",
                    duration_ms=5000,
                )
        elif manual:
            self.show_toast(
                f"GV Support Desk v{info.current_version} is up to date!", "ok", duration_ms=2600
            )

    def open_update_dialog(
        self, allow_reinstall: bool = False, *, force_check: bool = False
    ) -> None:
        initial = None if force_check else self._latest_update_info
        dlg = UpdateDialog(
            initial_info=initial,
            allow_reinstall=allow_reinstall,
            theme=self.settings.theme,
            fetcher=self._update_fetcher,
            downloader=self._update_downloader,
            text_fetcher=self._update_text_fetcher,
            install_paths=self._install_paths,
            parent=self,
        )
        dlg.updateChecked.connect(self._on_dialog_update_checked)
        dlg.versionSkipped.connect(self._on_update_version_skipped)
        dlg.installCompleted.connect(
            lambda: self.scenarios_view.refresh_install_status(
                get_install_status(paths=self._install_paths)
            )
        )
        dlg.restartRequested.connect(self._on_restart_to_installed)
        dlg.exec()

    def _on_dialog_update_checked(self, info: UpdateInfo) -> None:
        self._latest_update_info = info
        self.scenarios_view.set_update_info(info)
        self._style_update_pill()

    def _on_update_version_skipped(self, version: str) -> None:
        self.settings.skipped_update_version = version
        self.db.save_settings(self.settings)
        self.show_toast(f"Skipped update reminder for v{version}.", "info", duration_ms=2500)

    def _on_install_app_requested(self, create_desktop_shortcut: bool) -> None:
        res = install_app(
            create_desktop_shortcut=create_desktop_shortcut,
            paths=self._install_paths,
            refresh_caches=self._install_paths is None,
        )
        self.scenarios_view.refresh_install_status(
            res.status or get_install_status(paths=self._install_paths)
        )
        if not res.ok:
            self.show_toast(res.message, "error", duration_ms=4800)
            return
        self.show_toast(res.message, "ok", duration_ms=4200)
        st = res.status
        if (
            st is not None
            and st.is_frozen
            and not st.running_from_installed
            and res.installed_executable is not None
        ):
            ans = QMessageBox.question(
                self,
                f"{APP_NAME} Installed",
                f"{res.message}\n\nLaunch the installed app now and close this portable copy?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self._on_restart_to_installed(res.installed_executable)

    def _on_uninstall_app_requested(self) -> None:
        res = uninstall_app(
            paths=self._install_paths,
            refresh_caches=self._install_paths is None,
        )
        self.scenarios_view.refresh_install_status(
            res.status or get_install_status(paths=self._install_paths)
        )
        self.show_toast(res.message, "ok" if res.ok else "error", duration_ms=4500)

    def _on_restart_to_installed(self, executable_path: Path | None) -> None:
        if executable_path is not None:
            if not launch_installed_app(executable_path):
                self.show_toast(
                    f"Installed successfully! Re-open {APP_NAME} from your app menu.",
                    "ok",
                    duration_ms=4000,
                )
                return
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(120, app.quit)

    # ── Excel Online (Microsoft Graph Read-Only Live Sync) ─────────────────

    def _sync_excel_ui_state(self, status_text: str = "", kind: str = "info") -> None:
        if not hasattr(self, "excel_graph"):
            return
        connected = self.excel_graph.is_connected
        email = self.excel_graph.account_email
        poll_sec = self.settings.excel_poll_interval_sec if self.excel_graph.is_polling else None
        if not status_text:
            if connected and self.excel_graph.is_configured():
                poll_lbl = f"auto-polling every {self.settings.excel_poll_interval_sec}s" if self.settings.excel_poll_enabled else "manual sync only"
                status_text = f"Connected as {email} ({poll_lbl})."
                kind = "ok"
            elif connected:
                status_text = f"Signed in as {email}. Paste the Backlog Cases Excel Online URL below to start live sync."
                kind = "warn"
        self.scenarios_view.set_excel_connection_state(
            connected, email, status_text=status_text, kind=kind
        )
        self.shift_queue_view.set_excel_live_state(
            connected, email, polling_sec=poll_sec, syncing=False
        )

    def _on_excel_quick_action(self) -> None:
        if not EXCEL_ONLINE_UI_ENABLED:
            return
        if self.excel_graph.is_connected and self.excel_graph.is_configured():
            self.excel_graph.sync_now(manual=True)
        else:
            self.switch_page(3)
            self.scenarios_view.open_excel_tab()
            self.show_toast("Configure & sign in to Excel Online (Microsoft Graph) here.", "info")

    def _on_excel_sign_in_requested(self) -> None:
        self.scenarios_view.set_excel_connection_state(
            self.excel_graph.is_connected,
            self.excel_graph.account_email,
            status_text="Opening Microsoft sign-in in your browser...",
            kind="info",
        )
        self.excel_graph.sign_in_interactive()

    def _on_excel_sign_out_requested(self) -> None:
        self.excel_graph.sign_out()
        self.settings.excel_account_email = ""
        self.db.save_settings(self.settings)
        self._sync_excel_ui_state("Signed out of Microsoft 365.", kind="info")
        self.show_toast("Signed out of Microsoft 365.", "info")

    def _on_excel_sync_now_requested(self) -> None:
        self.excel_graph.sync_now(manual=True)

    def _on_excel_auth_changed(self, connected: bool, account_email: str) -> None:
        self.settings.excel_account_email = account_email if connected else ""
        self.db.save_settings(self.settings)
        self._sync_excel_ui_state()
        if connected:
            self.show_toast(f"Connected to Microsoft 365 as {account_email}!", "ok")

    def _on_excel_sync_started(self, is_manual: bool) -> None:
        self.scenarios_view.set_excel_syncing(True)
        self.shift_queue_view.set_excel_live_state(
            self.excel_graph.is_connected,
            self.excel_graph.account_email,
            syncing=True,
        )
        if is_manual:
            self.scenarios_view.set_excel_connection_state(
                self.excel_graph.is_connected,
                self.excel_graph.account_email,
                status_text="Pulling latest Backlog Cases rows from Excel Online (read-only)...",
                kind="info",
            )

    def _on_excel_snapshot_ready(
        self,
        snapshot: SheetSnapshot,
        content_changed: bool,
        is_manual: bool,
    ) -> None:
        self.scenarios_view.set_excel_syncing(False)
        poll_lbl = (
            f"polling every {self.settings.excel_poll_interval_sec}s"
            if self.excel_graph.is_polling
            else "manual sync"
        )
        status_msg = (
            f"Synced {snapshot.source_label} — {len(snapshot.rows)} row(s) "
            f"({len(snapshot.open_rows())} open) at {snapshot.loaded_at} ({poll_lbl})."
        )
        self._sync_excel_ui_state(status_msg, kind="ok")

        if content_changed or is_manual or not self.sheet_watcher.snapshot.rows:
            self.sheet_watcher.snapshot = snapshot
            self._on_sheet_snapshot_updated(snapshot)
            if is_manual and not content_changed:
                self.show_toast(
                    f"Excel Online up to date: {len(snapshot.rows)} row(s) ({len(snapshot.open_rows())} open).",
                    "ok",
                )

    def _on_excel_sync_error(self, message: str, is_manual: bool) -> None:
        self.scenarios_view.set_excel_syncing(False)
        self._sync_excel_ui_state(message, kind="error")
        if is_manual:
            self.show_toast(message, "error", duration_ms=5000)

    def _on_case_saved(self) -> None:
        self.shift_queue_view.reload()
        self._refresh_open_badge()

    def _refresh_open_badge(self) -> None:
        local_cnt = self.db.count_open_cases()
        sheet_cnt = (
            sum(1 for r in self.sheet_watcher.snapshot.open_rows() if r.case.case_type == "Live")
            if hasattr(self, "sheet_watcher")
            else 0
        )
        cnt = max(local_cnt, sheet_cnt)
        changed = self._last_open_cnt is not None and cnt != self._last_open_cnt
        self._last_open_cnt = cnt
        t = get_tokens(self.settings.theme)
        self.open_badge_lbl.setText(f"{cnt} open")
        if cnt > 0:
            self.open_badge_lbl.setStyleSheet(
                f"background-color: {t['amber_bg']}; color: {t['amber']}; "
                f"border: 1px solid {t['amber_border']}; border-radius: 4px; "
                "padding: 1px 6px; font-size: 10.5px; font-weight: 600;"
            )
        else:
            self.open_badge_lbl.setStyleSheet(
                f"background-color: {t['control']}; color: {t['muted']}; "
                f"border: 1px solid {t['border']}; border-radius: 4px; "
                "padding: 1px 6px; font-size: 10.5px;"
            )
        if changed and self._ui_ready:
            pulse_widget(
                self.open_badge_lbl,
                "amber" if cnt > 0 else "ok",
                self.settings.theme,
                duration_ms=460,
                radius=4.0,
            )

    def _update_clocks(self) -> None:
        brt_str = now_brt().strftime("%H:%M")
        utc_str = now_utc().strftime("%H:%M")
        self.brt_clock_btn.setText(f"BRT          {brt_str}")
        self.utc_clock_btn.setText(f"UTC          {utc_str}")
        self._clock_pulse_on = not self._clock_pulse_on
        t = get_tokens(self.settings.theme)
        dot_bg = t["accent"] if self._clock_pulse_on else t["accent_border"]
        self._live_dot.setStyleSheet(
            f"background-color: {dot_bg}; border-radius: 3px; border: none;"
        )

    def _copy_brt_clock(self) -> None:
        val = f"{now_brt().strftime('%H:%M')} BRT"
        copy_plain_text(val)
        pulse_widget(self.clock_card, "ok", self.settings.theme, duration_ms=380, radius=6.0)
        self.show_toast(f"Copied current time: {val}", "ok")

    def _copy_utc_clock(self) -> None:
        val = f"{now_utc().strftime('%H:%M')} UTC"
        copy_plain_text(val)
        pulse_widget(self.clock_card, "ok", self.settings.theme, duration_ms=380, radius=6.0)
        self.show_toast(f"Copied current Backoffice time: {val}", "ok")

    def _switch_shift(self, shift: str) -> None:
        self.settings.default_shift = shift
        self.db.save_settings(self.settings)
        self.quick_case_view.set_active_shift(shift)
        self.shift_queue_view.set_settings(self.settings)
        self.scenarios_view.sync_shift_from_sidebar(shift)
        self.show_toast(f"Active shift set to {shift}.", "ok")

    def _toggle_theme(self) -> None:
        new_mode = "light" if self.settings.theme == "dark" else "dark"
        self.settings.theme = new_mode
        self.db.save_settings(self.settings)
        self._apply_theme(new_mode)
        if self._ui_ready:
            label = "Light Mode" if new_mode == "light" else "Dark Mode"
            self.show_toast(f"Switched to {label}.", "info", duration_ms=1800)

    def _apply_theme(self, mode: str) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(mode))
        t = get_tokens(mode)

        self.brand_icon_lbl.setPixmap(make_app_icon_pixmap(34))
        self.brand_icon_lbl.setStyleSheet("background: transparent; border: none;")
        if mode == "dark":
            self.theme_toggle_btn.setText("  Dark Mode")
            self.theme_toggle_btn.setIcon(make_icon("moon", t["accent"], 14))
        else:
            self.theme_toggle_btn.setText("  Light Mode")
            self.theme_toggle_btn.setIcon(make_icon("sun", t["amber"], 14))

        self.toast.set_theme(mode)
        self.quick_case_view.apply_theme(mode)
        self.triage_view.apply_theme(mode)
        self.shift_queue_view.apply_theme(mode)
        self.scenarios_view.apply_theme(mode)
        self.switch_page(self.stack.currentIndex())
        self._refresh_open_badge()
        self._style_update_pill()

    def _on_settings_updated(self, settings: AppSettings) -> None:
        self.settings = settings
        if settings.default_shift == "Other":
            self.btn_shift_other.setChecked(True)
        else:
            self.btn_shift_night.setChecked(True)
        self.quick_case_view.set_settings(settings)
        self.shift_queue_view.set_settings(settings)
        new_watch = Path(settings.sheet_watch_dir or str(DEFAULT_WATCH_DIR))
        if hasattr(self, "sheet_watcher") and new_watch != self.sheet_watcher.watch_dir:
            self.sheet_watcher.set_watch_dir(new_watch)
        if hasattr(self, "excel_graph"):
            self.excel_graph.update_settings(settings)
            self._sync_excel_ui_state()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if hasattr(self, "excel_graph"):
            self.excel_graph.shutdown()
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            self._update_check_worker.wait(500)
        super().closeEvent(event)

    def show_toast(self, message: str, kind: str = "ok", duration_ms: int = 2500) -> None:
        if self.stack.currentIndex() == 0 and self.quick_case_view.sticky_footer.isVisible():
            clearance = self.quick_case_view.sticky_footer.height() + 12
        else:
            clearance = 64
        self.toast.set_bottom_clearance(clearance)
        self.toast.show_message(message, kind=kind, duration_ms=duration_ms)
