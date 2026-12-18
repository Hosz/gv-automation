"""PyInstaller top-level entrypoint shim for GV Support Desk."""

from app.main import main

if __name__ == "__main__":
    raise SystemExit(main())
