"""Application entrypoint for GV Support Desk (Python + PySide6)."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from app.config import APP_NAME
from app.db.database import Database
from app.db.seed import get_initial_scenarios
from app.ui.icons import make_app_icon
from app.ui.main_window import MainWindow
from app.ui.motion import install_tactile_feedback


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("gv-support-desk")
    app.setWindowIcon(make_app_icon())
    install_tactile_feedback(app)

    db = Database()
    db.seed_if_empty(get_initial_scenarios())

    window = MainWindow(db)
    window.show()
    exit_code = app.exec()
    db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
