"""Application entrypoint for GV Support Desk (Python + PySide6)."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from app.config import APP_NAME, APP_VERSION, ASSETS_DIR
from app.db.database import Database
from app.db.seed import get_initial_scenarios
from app.ui.icons import make_app_icon
from app.ui.main_window import MainWindow
from app.ui.motion import install_tactile_feedback


def _configure_windows_app_id() -> None:
    """Ensure Windows taskbar pins/shows the custom GV Support Desk icon cleanly."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "GamesValley.GVSupportDesk"
        )
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    flags = set(args[1:])

    if "--version" in flags:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    if "--install" in flags:
        from app.services.app_installer import install_app

        res = install_app(create_desktop_shortcut="--no-desktop" not in flags)
        if "--silent" not in flags:
            print(res.message, file=sys.stdout if res.ok else sys.stderr)
        return 0 if res.ok else 1

    if "--uninstall" in flags:
        from app.services.app_installer import uninstall_app

        res = uninstall_app()
        if "--silent" not in flags:
            print(res.message, file=sys.stdout if res.ok else sys.stderr)
        return 0 if res.ok else 1

    if "--check-update" in flags:
        from app.services.updater import check_for_updates

        info = check_for_updates()
        if not info.ok:
            print(info.error, file=sys.stderr)
            return 1
        if info.update_available:
            print(
                f"Update available: v{info.current_version} -> v{info.latest_version} ({info.release_url})"
            )
        else:
            print(f"{APP_NAME} v{info.current_version} is up to date.")
        return 0

    smoke_check = "--smoke-check" in flags
    qt_args = [args[0], *[a for a in args[1:] if a != "--smoke-check"]]

    _configure_windows_app_id()

    app = QApplication(qt_args)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName("gv-support-desk")
    app.setWindowIcon(make_app_icon())
    install_tactile_feedback(app)

    db = Database()
    db.seed_if_empty(get_initial_scenarios())

    window = MainWindow(db)
    if smoke_check:
        required_assets = (
            "app-icon.svg",
            "app-icon.png",
            "check-dark.svg",
            "check-light.svg",
            "chevron-dark.svg",
            "chevron-light.svg",
        )
        missing = [name for name in required_assets if not (ASSETS_DIR / name).is_file()]
        scenarios = len(db.list_scenarios())
        window.close()
        app.processEvents()
        db.close()
        if missing or scenarios == 0:
            print(f"SMOKE CHECK FAILED: missing={missing}, scenarios={scenarios}", file=sys.stderr)
            return 1
        print(f"SMOKE CHECK OK: {APP_NAME} {APP_VERSION} ({scenarios} scenarios, assets={ASSETS_DIR})")
        return 0

    window.show()
    exit_code = app.exec()
    db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
