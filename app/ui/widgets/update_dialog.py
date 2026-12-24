"""Modal dialog for scanning GitHub Releases, inspecting release notes, and 1-click self-update."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import shiboken6
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import APP_NAME, APP_VERSION, GITHUB_RELEASES_PAGE_URL, GITHUB_REPO
from app.services.app_installer import InstallPaths, get_install_status
from app.services.updater import (
    UpdateApplyResult,
    UpdateCheckWorker,
    UpdateInfo,
    UpdateInstallWorker,
)
from app.ui.icons import make_icon
from app.ui.motion import animate_fade_in, flash_button_confirm, pulse_widget, shake_widget
from app.ui.theme import get_tokens


class UpdateDialog(QDialog):
    """Displays release version comparison, release notes, SHA-256 download progress, and 1-click install."""

    versionSkipped = Signal(str)
    restartRequested = Signal(object)  # Path | None (None = external updater handles relaunch)
    updateChecked = Signal(object)  # UpdateInfo
    installCompleted = Signal()

    def __init__(
        self,
        *,
        initial_info: UpdateInfo | None = None,
        allow_reinstall: bool = False,
        theme: str = "dark",
        fetcher: Callable[[str, int], dict[str, Any]] | None = None,
        downloader: Callable[[str, Path, Callable[[int, int], None] | None], None] | None = None,
        text_fetcher: Callable[[str, int], str] | None = None,
        install_paths: InstallPaths | None = None,
        refresh_caches: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._info: UpdateInfo | None = initial_info
        self._allow_reinstall = allow_reinstall
        self._fetcher = fetcher
        self._downloader = downloader
        self._text_fetcher = text_fetcher
        self._install_paths = install_paths
        self._refresh_caches = refresh_caches
        self._check_worker: UpdateCheckWorker | None = None
        self._install_worker: UpdateInstallWorker | None = None
        self._apply_result: UpdateApplyResult | None = None

        self.setWindowTitle(f"{APP_NAME} — Updates & Direct Install")
        self.resize(620, 500)

        self._build_ui()
        if self._info is not None:
            self._render_info(self._info)
        else:
            self.start_check()

    @property
    def update_info(self) -> UpdateInfo | None:
        return self._info

    @property
    def apply_result(self) -> UpdateApplyResult | None:
        return self._apply_result

    def _build_ui(self) -> None:
        t = get_tokens(self._theme)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel("App Updates & Direct Release Install")
        title.setProperty("role", "pageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.status_badge = QLabel("Checking...")
        self.status_badge.setProperty("mono", True)
        hdr.addWidget(self.status_badge)
        root.addLayout(hdr)

        # Version & Asset summary card
        summary_card = QFrame()
        summary_card.setProperty("panel", True)
        sc_l = QVBoxLayout(summary_card)
        sc_l.setContentsMargins(12, 10, 12, 10)
        sc_l.setSpacing(6)

        ver_row = QHBoxLayout()
        self.ver_label = QLabel(f"Installed: v{APP_VERSION}   |   Latest: ...")
        self.ver_label.setProperty("mono", True)
        self.ver_label.setStyleSheet(f"color: {t['ink']}; font-size: 12.5px; font-weight: 600;")
        ver_row.addWidget(self.ver_label, 1)

        self.date_label = QLabel("")
        self.date_label.setProperty("mono", True)
        self.date_label.setProperty("role", "hint")
        ver_row.addWidget(self.date_label)
        sc_l.addLayout(ver_row)

        self.asset_label = QLabel(f"Source: github.com/{GITHUB_REPO}/releases")
        self.asset_label.setProperty("mono", True)
        self.asset_label.setProperty("role", "hint")
        self.asset_label.setWordWrap(True)
        sc_l.addWidget(self.asset_label)

        cur_status = get_install_status(paths=self._install_paths)
        self.desktop_chk = QCheckBox("Keep / create Desktop shortcut alongside Application Menu entry")
        self.desktop_chk.setChecked(cur_status.desktop_shortcut_exists or not cur_status.installed)
        sc_l.addWidget(self.desktop_chk)
        root.addWidget(summary_card)

        # Release notes
        rn_lbl = QLabel("RELEASE NOTES")
        rn_lbl.setProperty("role", "fieldLabel")
        root.addWidget(rn_lbl)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setReadOnly(True)
        self.notes_edit.setPlaceholderText("Checking GitHub Releases...")
        root.addWidget(self.notes_edit, 1)

        # Progress bar + live status line
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        root.addWidget(self.progress_bar)

        self.progress_lbl = QLabel("")
        self.progress_lbl.setProperty("mono", True)
        self.progress_lbl.setWordWrap(True)
        self.progress_lbl.hide()
        root.addWidget(self.progress_lbl)

        # Footer action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.recheck_btn = QPushButton("Check Again")
        self.recheck_btn.setIcon(make_icon("refresh", t["muted"], 13))
        self.recheck_btn.clicked.connect(self.start_check)

        self.open_page_btn = QPushButton("Open GitHub")
        self.open_page_btn.clicked.connect(self._open_release_page)

        self.skip_btn = QPushButton("Skip Version")
        self.skip_btn.clicked.connect(self._skip_version)
        self.skip_btn.hide()

        btn_row.addWidget(self.recheck_btn)
        btn_row.addWidget(self.open_page_btn)
        btn_row.addWidget(self.skip_btn)
        btn_row.addStretch()

        self.install_btn = QPushButton("Download && Install Update")
        self.install_btn.setProperty("variant", "primary")
        self.install_btn.setIcon(make_icon("download", t["accent_ink"], 14))
        self.install_btn.setMinimumHeight(34)
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self.start_install)

        self.relaunch_btn = QPushButton("Restart && Launch App")
        self.relaunch_btn.setProperty("variant", "primary")
        self.relaunch_btn.setIcon(make_icon("bolt", t["accent_ink"], 14))
        self.relaunch_btn.setMinimumHeight(34)
        self.relaunch_btn.clicked.connect(self._trigger_relaunch)
        self.relaunch_btn.hide()

        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)

        btn_row.addWidget(self.install_btn)
        btn_row.addWidget(self.relaunch_btn)
        btn_row.addWidget(self.close_btn)
        root.addLayout(btn_row)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        animate_fade_in(self, duration_ms=125, start_opacity=0.72)

    def _set_badge(self, text: str, tone: str = "neutral") -> None:
        t = get_tokens(self._theme)
        if tone == "ok":
            bg, fg, bd = t["accent_tint"], t["accent"], t["accent_border"]
        elif tone == "warn":
            bg, fg, bd = t["amber_bg"], t["amber"], t["amber_border"]
        elif tone == "error":
            bg, fg, bd = t["crimson_bg"], t["crimson"], t["crimson_border"]
        else:
            bg, fg, bd = t["control"], t["muted"], t["border"]
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 5px; padding: 3px 8px; font-size: 11px; font-weight: 600;"
        )

    def _set_progress_text(self, message: str, tone: str = "info") -> None:
        t = get_tokens(self._theme)
        color = (
            t["crimson"]
            if tone == "error"
            else (t["amber"] if tone == "warn" else (t["accent"] if tone == "ok" else t["muted"]))
        )
        self.progress_lbl.setStyleSheet(f"color: {color}; font-size: 11.5px; font-weight: 500;")
        self.progress_lbl.setText(message)
        self.progress_lbl.show()

    def start_check(self) -> None:
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        if self._install_worker is not None and self._install_worker.isRunning():
            return
        self._set_badge("Scanning...", "neutral")
        self.recheck_btn.setEnabled(False)
        self.install_btn.setEnabled(False)
        self.skip_btn.hide()
        self._set_progress_text(f"Checking github.com/{GITHUB_REPO}/releases/latest...", "info")

        self._check_worker = UpdateCheckWorker(
            current_version=APP_VERSION,
            repo=GITHUB_REPO,
            fetcher=self._fetcher,
            parent=self,
        )
        self._check_worker.completed.connect(self._on_check_done)
        self._check_worker.start()

    def _on_check_done(self, info: UpdateInfo) -> None:
        if not shiboken6.isValid(self):
            return
        self._info = info
        self.recheck_btn.setEnabled(True)
        self.updateChecked.emit(info)
        self._render_info(info)

    def _render_info(self, info: UpdateInfo) -> None:
        if not info.ok:
            self._set_badge("Check Failed", "error")
            self.ver_label.setText(f"Installed: v{info.current_version}   |   Latest: unavailable")
            self.date_label.setText(f"Checked {info.checked_at}" if info.checked_at else "")
            self.asset_label.setText(f"Repository: github.com/{GITHUB_REPO}")
            self.notes_edit.setPlainText(info.error)
            self.install_btn.setEnabled(False)
            self.skip_btn.hide()
            self._set_progress_text(info.error, "error")
            shake_widget(self.progress_lbl, amplitude=4.0, duration_ms=220)
            return

        self.ver_label.setText(
            f"Installed: v{info.current_version}   |   Latest: v{info.latest_version}"
        )
        self.date_label.setText(
            f"Published {info.published_at}" if info.published_at else f"Checked {info.checked_at}"
        )

        if info.asset is not None:
            mb = info.asset.size_bytes / (1024 * 1024) if info.asset.size_bytes > 0 else 0.0
            size_part = f" ({mb:.1f} MB)" if mb > 0 else ""
            sha_part = "  ·  SHA-256 verified" if info.checksums_url else ""
            self.asset_label.setText(f"Package: {info.asset.name}{size_part}{sha_part}")
        else:
            self.asset_label.setText(
                "No direct binary asset attached for this OS — use 'Open GitHub' to view release."
            )

        self.notes_edit.setPlainText(
            info.release_notes or f"Release {info.tag_name} published on GitHub."
        )

        if info.update_available:
            self._set_badge(f"Update v{info.latest_version} Ready", "warn")
            self.install_btn.setText(f"Download && Install v{info.latest_version}")
            self.install_btn.setEnabled(info.asset is not None)
            self.skip_btn.show()
            self._set_progress_text(
                "Ready to download, verify SHA-256, and update the app directly on this PC.",
                "ok",
            )
            pulse_widget(self.install_btn, "ok", self._theme, duration_ms=420, radius=6.0)
        else:
            self._set_badge("Up to Date", "ok")
            self.skip_btn.hide()
            if self._allow_reinstall and info.asset is not None:
                self.install_btn.setText(f"Install Standalone v{info.latest_version} on PC")
                self.install_btn.setEnabled(True)
                self._set_progress_text(
                    "You are already on the latest version. You can still install/refresh the standalone app on this PC.",
                    "info",
                )
            else:
                self.install_btn.setText("Up to Date")
                self.install_btn.setEnabled(False)
                self._set_progress_text(
                    f"GV Support Desk v{info.current_version} is already up to date.",
                    "ok",
                )

    def start_install(self) -> None:
        if self._info is None or not self._info.ok or self._info.asset is None:
            return
        if self._install_worker is not None and self._install_worker.isRunning():
            return

        self.install_btn.setEnabled(False)
        self.recheck_btn.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self.desktop_chk.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self._set_badge("Updating...", "warn")
        self._set_progress_text("Starting download...", "info")

        self._install_worker = UpdateInstallWorker(
            self._info,
            create_desktop_shortcut=self.desktop_chk.isChecked(),
            downloader=self._downloader,
            text_fetcher=self._text_fetcher,
            paths=self._install_paths,
            refresh_caches=self._refresh_caches,
            parent=self,
        )
        self._install_worker.progress.connect(self._on_install_progress)
        self._install_worker.completed.connect(self._on_install_done)
        self._install_worker.start()

    def _on_install_progress(self, pct: int, msg: str) -> None:
        if not shiboken6.isValid(self):
            return
        self.progress_bar.setValue(pct)
        self._set_progress_text(msg, "info")

    def _on_install_done(self, result: UpdateApplyResult) -> None:
        if not shiboken6.isValid(self):
            return
        self._apply_result = result
        self.recheck_btn.setEnabled(True)
        self.desktop_chk.setEnabled(True)

        if not result.ok:
            self._set_badge("Update Failed", "error")
            self.install_btn.setEnabled(True)
            self._set_progress_text(result.message, "error")
            shake_widget(self.progress_lbl, amplitude=4.0, duration_ms=240)
            return

        self.progress_bar.setValue(100)
        self._set_badge("Installed", "ok")
        self._set_progress_text(result.message, "ok")
        self.installCompleted.emit()

        if result.restart_handled_externally:
            # Windows detached helper swaps the locked .exe as soon as this process exits
            self.restartRequested.emit(None)
            self.accept()
            return

        self.install_btn.hide()
        self.skip_btn.hide()
        self.relaunch_btn.show()
        self.close_btn.setText("Later")
        flash_button_confirm(self.relaunch_btn, "Ready!", kind="ok", duration_ms=1000, theme=self._theme)

    def _trigger_relaunch(self) -> None:
        exe = self._apply_result.installed_executable if self._apply_result else None
        self.restartRequested.emit(exe)
        self.accept()

    def _open_release_page(self) -> None:
        url = (self._info.release_url if self._info else "") or GITHUB_RELEASES_PAGE_URL
        QDesktopServices.openUrl(QUrl(url))

    def _skip_version(self) -> None:
        if self._info and self._info.latest_version:
            self.versionSkipped.emit(self._info.latest_version)
            self.accept()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        for worker in (self._check_worker, self._install_worker):
            if worker is not None and worker.isRunning():
                worker.wait(500)
        super().closeEvent(event)
