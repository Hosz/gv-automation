#!/usr/bin/env bash
# Install (or --uninstall) GV Support Desk directly onto your Linux PC.
# Automatically works in 3 modes:
#   1. Standalone GitHub Release tarball (./install.sh next to ./gv-support-desk binary)
#   2. Git checkout with local uv/.venv (./scripts/install-linux.sh)
#   3. Direct 1-line remote install (no manual release download needed!):
#        curl -fsSL https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-linux.sh | bash
#
# Flags:
#   --release     Force downloading & installing the latest standalone GitHub Release binary
#   --desktop     Also create a Desktop shortcut (.desktop)
#   --uninstall   Remove launcher, menu entry, icons & binary (preserves local DB & sheet_sync/)

set -euo pipefail

APP_ID="gv-support-desk"
APP_NAME="GV Support Desk"
GITHUB_REPO="${GV_GITHUB_REPO:-Hosz/gv-automation}"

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

FORCE_RELEASE=0
CREATE_DESKTOP=0
DO_UNINSTALL=0

for arg in "$@"; do
    case "$arg" in
        --uninstall) DO_UNINSTALL=1 ;;
        --release)   FORCE_RELEASE=1 ;;
        --desktop)   CREATE_DESKTOP=1 ;;
        *)
            echo "Unknown option: $arg" >&2
            echo "Usage: install-linux.sh [--release] [--desktop] [--uninstall]" >&2
            exit 1
            ;;
    esac
done

resolve_desktop_dir() {
    if command -v xdg-user-dir >/dev/null 2>&1; then
        local d
        d="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
        if [[ -n "$d" && -d "$d" ]]; then
            echo "$d"
            return
        fi
    fi
    echo "$HOME/Desktop"
}

DESKTOP_SHORTCUT_PATH="$(resolve_desktop_dir)/$APP_ID.desktop"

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

if [[ "$DO_UNINSTALL" -eq 1 ]]; then
    rm -f "$LAUNCHER_PATH" "$DESKTOP_PATH" "$DESKTOP_SHORTCUT_PATH" "$ICON_SVG_DST" "$ICON_PNG_DST"
    rm -rf "$INSTALL_BIN_DIR"
    refresh_desktop_caches
    echo "Uninstalled $APP_NAME desktop app, launcher, and icons."
    echo "(User data in $DATA_HOME/$APP_ID/gv_support.db, if any, was preserved.)"
    exit 0
fi

SCRIPT_DIR=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]:-}" ]]; then
    SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
fi

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_SCALABLE_DIR" "$ICON_PNG_DIR"

MODE=""
ICON_SVG_SRC=""
ICON_PNG_SRC=""
TMP_STAGE=""
cleanup() {
    if [[ -n "$TMP_STAGE" && -d "$TMP_STAGE" ]]; then
        rm -rf "$TMP_STAGE"
    fi
}
trap cleanup EXIT

install_standalone_binary() {
    local bin_src="$1"
    mkdir -p "$INSTALL_BIN_DIR"
    local tmp_bin="$INSTALL_BIN_DIR/.${APP_ID}.tmp.$$"
    cp -f "$bin_src" "$tmp_bin"
    chmod +x "$tmp_bin"
    mv -f "$tmp_bin" "$INSTALL_BIN_DIR/$APP_ID"

    cat > "$LAUNCHER_PATH" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export PATH="\$HOME/.local/bin:\$PATH"
exec "$INSTALL_BIN_DIR/$APP_ID" "\$@"
EOF
    chmod +x "$LAUNCHER_PATH"
}

if [[ "$FORCE_RELEASE" -eq 0 && -n "$SCRIPT_DIR" && -x "$SCRIPT_DIR/$APP_ID" && ! -d "$SCRIPT_DIR/$APP_ID" ]]; then
    # Mode 1: Local extracted standalone release bundle
    MODE="release-binary"
    install_standalone_binary "$SCRIPT_DIR/$APP_ID"
    ICON_SVG_SRC="$SCRIPT_DIR/app-icon.svg"
    ICON_PNG_SRC="$SCRIPT_DIR/app-icon.png"
elif [[ "$FORCE_RELEASE" -eq 0 && -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/../app/main.py" ]]; then
    # Mode 2: Local git checkout (script lives inside <repo>/scripts/install-linux.sh)
    REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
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
else
    # Mode 3: Direct remote bootstrap from latest GitHub Release (zero manual downloads)
    MODE="remote-release"
    if ! command -v curl >/dev/null 2>&1; then
        echo "Error: 'curl' is required for direct remote installation." >&2
        exit 1
    fi
    if ! command -v tar >/dev/null 2>&1; then
        echo "Error: 'tar' is required for direct remote installation." >&2
        exit 1
    fi

    TMP_STAGE="$(mktemp -d -t gv_support_install_XXXXXX)"
    API_URL="https://api.github.com/repos/${GITHUB_REPO}/releases/latest"
    echo "Fetching latest $APP_NAME release from github.com/${GITHUB_REPO}..."
    RELEASE_JSON="$(curl -fsSL -H "Accept: application/vnd.github+json" -H "User-Agent: GV-Support-Desk-Installer" "$API_URL")"

    TAR_URL="$(printf '%s' "$RELEASE_JSON" | grep -oE 'https://[^"]+linux-x64\.tar\.gz' | head -n 1 || true)"
    SUMS_URL="$(printf '%s' "$RELEASE_JSON" | grep -oE 'https://[^"]+SHA256SUMS\.txt' | head -n 1 || true)"

    if [[ -z "$TAR_URL" ]]; then
        echo "Error: Could not find a Linux x64 .tar.gz asset in the latest GitHub Release." >&2
        exit 1
    fi

    TAR_NAME="$(basename "$TAR_URL")"
    TAR_FILE="$TMP_STAGE/$TAR_NAME"
    echo "Downloading $TAR_NAME..."
    curl -fL --progress-bar -o "$TAR_FILE" "$TAR_URL"

    if [[ -n "$SUMS_URL" ]] && command -v sha256sum >/dev/null 2>&1; then
        echo "Verifying SHA-256 checksum..."
        SUMS_FILE="$TMP_STAGE/SHA256SUMS.txt"
        if curl -fsSL -o "$SUMS_FILE" "$SUMS_URL"; then
            EXPECTED="$(grep -E "[[:space:]]\*?${TAR_NAME}$" "$SUMS_FILE" | awk '{print $1}' | head -n 1 || true)"
            if [[ -n "$EXPECTED" ]]; then
                ACTUAL="$(sha256sum "$TAR_FILE" | awk '{print $1}')"
                if [[ "${ACTUAL,,}" != "${EXPECTED,,}" ]]; then
                    echo "Error: SHA-256 verification failed for $TAR_NAME!" >&2
                    echo "  Expected: $EXPECTED" >&2
                    echo "  Actual  : $ACTUAL" >&2
                    exit 1
                fi
                echo "SHA-256 verified OK."
            fi
        fi
    fi

    EXTRACT_DIR="$TMP_STAGE/extracted"
    mkdir -p "$EXTRACT_DIR"
    tar -xzf "$TAR_FILE" -C "$EXTRACT_DIR"

    BIN_FOUND="$(find "$EXTRACT_DIR" -type f -name "$APP_ID" | head -n 1 || true)"
    if [[ -z "$BIN_FOUND" ]]; then
        echo "Error: Archive did not contain '$APP_ID' executable." >&2
        exit 1
    fi

    install_standalone_binary "$BIN_FOUND"
    ICON_SVG_SRC="$(find "$EXTRACT_DIR" -type f -name "app-icon.svg" | head -n 1 || true)"
    ICON_PNG_SRC="$(find "$EXTRACT_DIR" -type f -name "app-icon.png" | head -n 1 || true)"
fi

if [[ -n "$ICON_SVG_SRC" && -f "$ICON_SVG_SRC" ]]; then
    cp -f "$ICON_SVG_SRC" "$ICON_SVG_DST"
fi
if [[ -n "$ICON_PNG_SRC" && -f "$ICON_PNG_SRC" ]]; then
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

if [[ "$CREATE_DESKTOP" -eq 1 ]]; then
    mkdir -p "$(dirname "$DESKTOP_SHORTCUT_PATH")"
    cp -f "$DESKTOP_PATH" "$DESKTOP_SHORTCUT_PATH"
    chmod +x "$DESKTOP_SHORTCUT_PATH"
fi

refresh_desktop_caches

echo "Installed $APP_NAME ($MODE)"
echo "  Launcher : $LAUNCHER_PATH"
echo "  Desktop  : $DESKTOP_PATH"
echo "  Icon SVG : $ICON_SVG_DST"
echo "  Icon PNG : $ICON_PNG_DST"
if [[ "$CREATE_DESKTOP" -eq 1 ]]; then
    echo "  Shortcut : $DESKTOP_SHORTCUT_PATH"
fi
echo ""
echo "You can now open '$APP_NAME' from your application menu (Kickoff / KRunner / GNOME Overview)."
echo "Future updates can be scanned and installed directly inside the app (App & Updates)."
echo "To uninstall later: $LAUNCHER_PATH --uninstall"
