#!/usr/bin/env bash
# Install (or --uninstall) GV Support Desk into the current user's Linux desktop menu.
# Works in both modes:
#   1. Standalone GitHub Release tarball (contains ./gv-support-desk binary alongside install.sh)
#   2. Git checkout with local uv/.venv (launches directly via .venv/bin/python -m app.main)

set -euo pipefail

APP_ID="gv-support-desk"
APP_NAME="GV Support Desk"

BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS_DIR="$DATA_HOME/applications"
ICON_SCALABLE_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$DATA_HOME/icons/hicolor/512x512/apps"
INSTALL_BIN_DIR="$DATA_HOME/$APP_ID/bin"

LAUNCHER_PATH="$BIN_DIR/$APP_ID"
DESKTOP_PATH="$APPS_DIR/$APP_ID.desktop"
ICON_SVG_DST="$ICON_SCALABLE_DIR/$APP_ID.svg"
ICON_PNG_DST="$ICON_PNG_DIR/$APP_ID.png"

refresh_desktop_caches() {
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -f "$DATA_HOME/icons/hicolor/index.theme" ]]; then
        gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
    fi
    if command -v kbuildsycoca6 >/dev/null 2>&1; then
        kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
    elif command -v kbuildsycoca5 >/dev/null 2>&1; then
        kbuildsycoca5 --noincremental >/dev/null 2>&1 || true
    fi
}

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$LAUNCHER_PATH" "$DESKTOP_PATH" "$ICON_SVG_DST" "$ICON_PNG_DST"
    rm -rf "$INSTALL_BIN_DIR"
    refresh_desktop_caches
    echo "Uninstalled $APP_NAME desktop launcher and icons."
    echo "(User data in $DATA_HOME/$APP_ID/gv_support.db, if any, was preserved.)"
    exit 0
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_SCALABLE_DIR" "$ICON_PNG_DIR"

MODE=""
ICON_SVG_SRC=""
ICON_PNG_SRC=""

if [[ -x "$SCRIPT_DIR/$APP_ID" && ! -d "$SCRIPT_DIR/$APP_ID" ]]; then
    # Mode 1: Standalone release bundle
    MODE="release-binary"
    mkdir -p "$INSTALL_BIN_DIR"
    cp -f "$SCRIPT_DIR/$APP_ID" "$INSTALL_BIN_DIR/$APP_ID"
    chmod +x "$INSTALL_BIN_DIR/$APP_ID"

    cat > "$LAUNCHER_PATH" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PATH="\$HOME/.local/bin:\$PATH"
exec "$INSTALL_BIN_DIR/$APP_ID" "\$@"
EOF
    chmod +x "$LAUNCHER_PATH"

    ICON_SVG_SRC="$SCRIPT_DIR/app-icon.svg"
    ICON_PNG_SRC="$SCRIPT_DIR/app-icon.png"
else
    # Mode 2: Git checkout (script lives inside <repo>/scripts/install-linux.sh)
    REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
    if [[ ! -f "$REPO_ROOT/app/main.py" ]]; then
        echo "Error: Could not locate either a standalone '$APP_ID' binary or '$REPO_ROOT/app/main.py'." >&2
        exit 1
    fi
    MODE="repo-venv"

    VENV_PY="$REPO_ROOT/.venv/bin/python"
    if [[ ! -x "$VENV_PY" ]]; then
        if command -v uv >/dev/null 2>&1; then
            echo "Setting up .venv via uv sync..."
            (cd "$REPO_ROOT" && uv sync)
        else
            echo "Error: $VENV_PY not found and 'uv' is not installed. Run 'uv sync' first." >&2
            exit 1
        fi
    fi

    cat > "$LAUNCHER_PATH" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PATH="\$HOME/.local/bin:\$PATH"
cd "$REPO_ROOT"
exec "$VENV_PY" -m app.main "\$@"
EOF
    chmod +x "$LAUNCHER_PATH"

    ICON_SVG_SRC="$REPO_ROOT/app/ui/assets/app-icon.svg"
    ICON_PNG_SRC="$REPO_ROOT/app/ui/assets/app-icon.png"
fi

if [[ -f "$ICON_SVG_SRC" ]]; then
    cp -f "$ICON_SVG_SRC" "$ICON_SVG_DST"
fi
if [[ -f "$ICON_PNG_SRC" ]]; then
    cp -f "$ICON_PNG_SRC" "$ICON_PNG_DST"
fi

cat > "$DESKTOP_PATH" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$APP_NAME
GenericName=L1 & NOC Support Cockpit
Comment=Desktop L1/NOC support cockpit with Excel Online automation and AI triage
Exec=$LAUNCHER_PATH
Icon=$APP_ID
Terminal=false
Categories=Utility;
Keywords=support;noc;excel;tickets;gv;helpdesk;
StartupNotify=true
StartupWMClass=$APP_ID
EOF

refresh_desktop_caches

echo "Installed $APP_NAME ($MODE)"
echo "  Launcher : $LAUNCHER_PATH"
echo "  Desktop  : $DESKTOP_PATH"
echo "  Icon SVG : $ICON_SVG_DST"
echo "  Icon PNG : $ICON_PNG_DST"
echo ""
echo "You can now open '$APP_NAME' from your application menu (Kickoff / KRunner / GNOME Overview)."
echo "To uninstall later, run: $(basename "$0") --uninstall"
