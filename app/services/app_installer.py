"""Direct per-user PC installation & uninstallation service (Linux XDG & Windows native)."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.config import (
    APP_ID,
    APP_NAME,
    APP_PUBLISHER,
    APP_VERSION,
    ASSETS_DIR,
    BASE_DIR,
    IS_FROZEN,
    WINDOWS_UNINSTALL_REG_KEY,
)

_WINDOWS_EXE_NAME = "GVSupportDesk.exe"
_WINDOWS_LAUNCHER_VBS = "GVSupportDesk.vbs"
_WINDOWS_LAUNCHER_CMD = "GVSupportDesk.cmd"


@dataclass
class InstallPaths:
    platform: str
    install_dir: Path
    executable_path: Path
    launcher_path: Path
    menu_shortcut_path: Path
    desktop_shortcut_path: Path
    icon_svg_path: Path | None = None
    icon_png_path: Path | None = None
    icon_ico_path: Path | None = None


@dataclass
class InstallStatus:
    installed: bool
    mode: str  # "standalone" | "source-venv" | "not-installed"
    running_from_installed: bool
    is_frozen: bool
    install_dir: Path
    executable_path: Path
    menu_shortcut_path: Path
    desktop_shortcut_exists: bool
    platform: str
    detail: str


@dataclass
class InstallResult:
    ok: bool
    message: str
    status: InstallStatus | None = None
    installed_executable: Path | None = None


def _resolve_linux_desktop_dir(home: Path) -> Path:
    """Resolve the user's localized Desktop folder via XDG user-dirs.dirs, fallback ~/Desktop."""
    user_dirs = home / ".config" / "user-dirs.dirs"
    if user_dirs.is_file():
        try:
            text = user_dirs.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'^\s*XDG_DESKTOP_DIR\s*=\s*"([^"]+)"', text, re.MULTILINE)
            if m:
                raw = m.group(1).replace("$HOME", str(home))
                candidate = Path(raw)
                if candidate.is_dir():
                    return candidate
        except OSError:
            pass
    return home / "Desktop"


def get_install_paths(
    *,
    platform: str | None = None,
    home: Path | None = None,
    local_appdata: Path | None = None,
    appdata: Path | None = None,
    xdg_data_home: Path | None = None,
    xdg_bin_home: Path | None = None,
    desktop_dir: Path | None = None,
) -> InstallPaths:
    """Compute canonical per-user installation paths (zero admin/sudo required)."""
    plat = (platform or sys.platform).lower()
    user_home = home or Path.home()

    if plat == "win32":
        la = local_appdata or Path(
            os.environ.get("LOCALAPPDATA") or (user_home / "AppData" / "Local")
        )
        ad = appdata or Path(
            os.environ.get("APPDATA") or (user_home / "AppData" / "Roaming")
        )
        desk = desktop_dir or (user_home / "Desktop")
        install_dir = la / "GVSupportDesk" / "app"
        exe_path = install_dir / _WINDOWS_EXE_NAME
        return InstallPaths(
            platform="win32",
            install_dir=install_dir,
            executable_path=exe_path,
            launcher_path=exe_path,
            menu_shortcut_path=ad
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / f"{APP_NAME}.lnk",
            desktop_shortcut_path=desk / f"{APP_NAME}.lnk",
            icon_ico_path=install_dir / "app-icon.ico",
        )

    data_home = xdg_data_home or Path(
        os.environ.get("XDG_DATA_HOME") or (user_home / ".local" / "share")
    )
    bin_home = xdg_bin_home or Path(
        os.environ.get("XDG_BIN_HOME") or (user_home / ".local" / "bin")
    )
    desk = desktop_dir or _resolve_linux_desktop_dir(user_home)
    install_dir = data_home / APP_ID / "bin"
    return InstallPaths(
        platform="linux",
        install_dir=install_dir,
        executable_path=install_dir / APP_ID,
        launcher_path=bin_home / APP_ID,
        menu_shortcut_path=data_home / "applications" / f"{APP_ID}.desktop",
        desktop_shortcut_path=desk / f"{APP_ID}.desktop",
        icon_svg_path=data_home / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
        icon_png_path=data_home / "icons" / "hicolor" / "512x512" / "apps" / f"{APP_ID}.png",
    )


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a).lower() == str(b).lower()


def get_install_status(
    *,
    paths: InstallPaths | None = None,
    current_executable: Path | None = None,
    is_frozen: bool | None = None,
) -> InstallStatus:
    """Inspect whether GV Support Desk is installed as a native desktop app on this PC."""
    p = paths or get_install_paths()
    frozen = IS_FROZEN if is_frozen is None else is_frozen
    cur_exe = current_executable or Path(sys.executable)
    desk_exists = p.desktop_shortcut_path.exists()

    if p.platform == "win32":
        standalone_exists = p.executable_path.is_file()
        vbs_exists = (p.install_dir / _WINDOWS_LAUNCHER_VBS).is_file()
        menu_exists = p.menu_shortcut_path.is_file()
        if standalone_exists and (menu_exists or desk_exists):
            mode = "standalone"
            installed = True
        elif standalone_exists:
            mode = "standalone"
            installed = True
        elif vbs_exists and (menu_exists or desk_exists):
            mode = "source-venv"
            installed = True
        else:
            mode = "not-installed"
            installed = False

        running_installed = frozen and standalone_exists and _same_path(cur_exe, p.executable_path)
        if installed:
            detail = (
                f"Installed ({'Standalone App' if mode == 'standalone' else 'Local Python'}) at {p.install_dir}"
            )
        else:
            detail = "Not installed on this PC (running portable / from source)."
        return InstallStatus(
            installed=installed,
            mode=mode,
            running_from_installed=running_installed,
            is_frozen=frozen,
            install_dir=p.install_dir,
            executable_path=p.executable_path,
            menu_shortcut_path=p.menu_shortcut_path,
            desktop_shortcut_exists=desk_exists,
            platform=p.platform,
            detail=detail,
        )

    # Linux XDG status
    standalone_exists = p.executable_path.is_file()
    launcher_exists = p.launcher_path.is_file()
    menu_exists = p.menu_shortcut_path.is_file()

    mode = "not-installed"
    installed = False
    if standalone_exists and menu_exists and launcher_exists:
        mode = "standalone"
        installed = True
    elif launcher_exists and menu_exists:
        try:
            launcher_txt = p.launcher_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            launcher_txt = ""
        if str(p.executable_path) in launcher_txt and standalone_exists:
            mode = "standalone"
        else:
            mode = "source-venv"
        installed = True
    elif standalone_exists:
        mode = "standalone"
        installed = True

    running_installed = frozen and standalone_exists and _same_path(cur_exe, p.executable_path)
    if installed:
        label = "Standalone App" if mode == "standalone" else "Local Source (.venv)"
        detail = f"Installed ({label}) — menu entry at {p.menu_shortcut_path}"
    else:
        detail = "Not installed in desktop menu yet."

    return InstallStatus(
        installed=installed,
        mode=mode,
        running_from_installed=running_installed,
        is_frozen=frozen,
        install_dir=p.install_dir,
        executable_path=p.executable_path,
        menu_shortcut_path=p.menu_shortcut_path,
        desktop_shortcut_exists=desk_exists,
        platform=p.platform,
        detail=detail,
    )


def _chmod_exec(path: Path) -> None:
    try:
        cur = path.stat().st_mode
        path.chmod(cur | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass


def _atomic_copy_executable(src: Path, dst: Path) -> None:
    """Copy a binary into place atomically so replacing a running Linux binary succeeds cleanly."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if _same_path(src, dst):
        _chmod_exec(dst)
        return
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".tmp", dir=str(dst.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src, tmp_path)
        _chmod_exec(tmp_path)
        os.replace(tmp_path, dst)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _refresh_linux_desktop_caches(data_home: Path) -> None:
    apps_dir = data_home / "applications"
    icon_root = data_home / "icons" / "hicolor"
    cmds: list[list[str]] = []
    if shutil.which("update-desktop-database"):
        cmds.append(["update-desktop-database", str(apps_dir)])
    if shutil.which("gtk-update-icon-cache") and (icon_root / "index.theme").is_file():
        cmds.append(["gtk-update-icon-cache", "-f", "-t", str(icon_root)])
    if shutil.which("kbuildsycoca6"):
        cmds.append(["kbuildsycoca6", "--noincremental"])
    elif shutil.which("kbuildsycoca5"):
        cmds.append(["kbuildsycoca5", "--noincremental"])

    for cmd in cmds:
        try:
            subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
        except Exception:
            pass


def _ps_quote(value: str) -> str:
    """Safely quote a string as a PowerShell single-quoted literal."""
    return "'" + value.replace("'", "''") + "'"


def _create_windows_shortcut(
    shortcut_path: Path,
    target_path: Path,
    *,
    arguments: str = "",
    working_dir: Path | None = None,
    icon_path: Path | None = None,
    description: str = "",
) -> None:
    """Create a native Windows .lnk shortcut via WScript.Shell (zero external packages)."""
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "$ws = New-Object -ComObject WScript.Shell",
        f"$sc = $ws.CreateShortcut({_ps_quote(str(shortcut_path))})",
        f"$sc.TargetPath = {_ps_quote(str(target_path))}",
    ]
    if arguments:
        lines.append(f"$sc.Arguments = {_ps_quote(arguments)}")
    if working_dir is not None:
        lines.append(f"$sc.WorkingDirectory = {_ps_quote(str(working_dir))}")
    if icon_path is not None and icon_path.exists():
        lines.append(f"$sc.IconLocation = {_ps_quote(f'{icon_path},0')}")
    if description:
        lines.append(f"$sc.Description = {_ps_quote(description)}")
    lines.append("$sc.Save()")

    script = "; ".join(lines)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=20,
        creationflags=creationflags,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Failed to create Windows shortcut {shortcut_path.name}: {err}")


def _write_windows_uninstall_registry(
    *,
    install_dir: Path,
    uninstall_cmd: str,
    icon_path: Path,
    version: str = APP_VERSION,
    estimated_kb: int = 65000,
) -> None:
    """Register GV Support Desk in HKCU Apps & Features (no admin rights needed)."""
    if sys.platform != "win32":
        return
    try:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            WINDOWS_UNINSTALL_REG_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(icon_path))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, uninstall_cmd)
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f"{uninstall_cmd} --silent")
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, max(1024, estimated_kb))
    except OSError:
        pass


def _delete_windows_uninstall_registry() -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg

        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, WINDOWS_UNINSTALL_REG_KEY)
    except OSError:
        pass


def _build_linux_desktop_entry(launcher_path: Path) -> str:
    return (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=L1 & NOC Support Cockpit\n"
        "Comment=Desktop L1/NOC support cockpit with Excel Online automation and AI triage\n"
        f"Exec={launcher_path}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "Keywords=support;noc;excel;tickets;gv;helpdesk;\n"
        "StartupNotify=true\n"
        f"StartupWMClass={APP_ID}\n"
    )


def install_app(
    *,
    create_desktop_shortcut: bool = True,
    source_binary: Path | None = None,
    icon_svg_src: Path | None = None,
    icon_png_src: Path | None = None,
    icon_ico_src: Path | None = None,
    version: str = APP_VERSION,
    paths: InstallPaths | None = None,
    is_frozen: bool | None = None,
    current_executable: Path | None = None,
    repo_root: Path | None = None,
    refresh_caches: bool = True,
) -> InstallResult:
    """Install GV Support Desk directly onto this PC (native menu, icons & self-updating path)."""
    p = paths or get_install_paths()
    frozen = IS_FROZEN if is_frozen is None else is_frozen
    cur_exe = current_executable or Path(sys.executable)
    binary = source_binary or (cur_exe if frozen else None)

    svg_src = icon_svg_src or (ASSETS_DIR / "app-icon.svg")
    png_src = icon_png_src or (ASSETS_DIR / "app-icon.png")
    ico_src = icon_ico_src or (ASSETS_DIR / "app-icon.ico")

    try:
        if p.platform == "win32":
            p.install_dir.mkdir(parents=True, exist_ok=True)
            if p.icon_ico_path is not None and ico_src.is_file():
                shutil.copy2(ico_src, p.icon_ico_path)

            if binary is not None and binary.is_file():
                if not _same_path(binary, p.executable_path):
                    shutil.copy2(binary, p.executable_path)
                target_path = p.executable_path
                uninstall_cmd = f'"{p.executable_path}" --uninstall'
                est_kb = max(1024, p.executable_path.stat().st_size // 1024)
            else:
                root = repo_root or BASE_DIR
                pythonw = cur_exe.with_name("pythonw.exe")
                py_exec = pythonw if pythonw.is_file() else cur_exe
                vbs_path = p.install_dir / _WINDOWS_LAUNCHER_VBS
                cmd_path = p.install_dir / _WINDOWS_LAUNCHER_CMD
                cmd_path.write_text(
                    f'@echo off\r\ncd /d "{root}"\r\nstart "" "{py_exec}" -m app.main %*\r\n',
                    encoding="utf-8",
                )
                vbs_script = (
                    'Set sh = CreateObject("WScript.Shell")\r\n'
                    f'sh.CurrentDirectory = "{root}"\r\n'
                    f'sh.Run """{py_exec}"" -m app.main", 0, False\r\n'
                )
                vbs_path.write_text(vbs_script, encoding="utf-8")
                target_path = vbs_path
                uninstall_cmd = f'"{cur_exe}" -m app.main --uninstall'
                est_kb = 12000

            icon_for_sc = (
                p.icon_ico_path
                if (p.icon_ico_path is not None and p.icon_ico_path.is_file())
                else target_path
            )
            if sys.platform == "win32":
                _create_windows_shortcut(
                    p.menu_shortcut_path,
                    target_path,
                    working_dir=p.install_dir,
                    icon_path=icon_for_sc,
                    description="GV Support Desk — L1/NOC Technical Support Cockpit",
                )
                if create_desktop_shortcut:
                    _create_windows_shortcut(
                        p.desktop_shortcut_path,
                        target_path,
                        working_dir=p.install_dir,
                        icon_path=icon_for_sc,
                        description="GV Support Desk — L1/NOC Technical Support Cockpit",
                    )
                _write_windows_uninstall_registry(
                    install_dir=p.install_dir,
                    uninstall_cmd=uninstall_cmd,
                    icon_path=icon_for_sc,
                    version=version,
                    estimated_kb=est_kb,
                )
            else:
                # Headless / cross-platform test simulation
                p.menu_shortcut_path.parent.mkdir(parents=True, exist_ok=True)
                p.menu_shortcut_path.write_text(f"TARGET={target_path}\n", encoding="utf-8")
                if create_desktop_shortcut:
                    p.desktop_shortcut_path.parent.mkdir(parents=True, exist_ok=True)
                    p.desktop_shortcut_path.write_text(f"TARGET={target_path}\n", encoding="utf-8")

            status = get_install_status(paths=p, current_executable=cur_exe, is_frozen=frozen)
            return InstallResult(
                ok=True,
                message=f"Installed {APP_NAME} to {p.install_dir} (Start Menu shortcut ready).",
                status=status,
                installed_executable=target_path,
            )

        # ── Linux XDG installation ──
        p.launcher_path.parent.mkdir(parents=True, exist_ok=True)
        p.menu_shortcut_path.parent.mkdir(parents=True, exist_ok=True)

        if binary is not None and binary.is_file():
            _atomic_copy_executable(binary, p.executable_path)
            launcher_script = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                'export PATH="$HOME/.local/bin:$PATH"\n'
                f'exec "{p.executable_path}" "$@"\n'
            )
            installed_target = p.executable_path
            mode_label = "standalone app"
        else:
            root = repo_root or BASE_DIR
            launcher_script = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                'export PATH="$HOME/.local/bin:$PATH"\n'
                f'cd "{root}"\n'
                f'exec "{cur_exe}" -m app.main "$@"\n'
            )
            installed_target = p.launcher_path
            mode_label = "local app launcher"

        p.launcher_path.write_text(launcher_script, encoding="utf-8")
        _chmod_exec(p.launcher_path)

        if p.icon_svg_path is not None and svg_src.is_file():
            p.icon_svg_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(svg_src, p.icon_svg_path)
        if p.icon_png_path is not None and png_src.is_file():
            p.icon_png_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(png_src, p.icon_png_path)

        desktop_entry = _build_linux_desktop_entry(p.launcher_path)
        p.menu_shortcut_path.write_text(desktop_entry, encoding="utf-8")

        if create_desktop_shortcut:
            p.desktop_shortcut_path.parent.mkdir(parents=True, exist_ok=True)
            p.desktop_shortcut_path.write_text(desktop_entry, encoding="utf-8")
            _chmod_exec(p.desktop_shortcut_path)

        if refresh_caches:
            _refresh_linux_desktop_caches(p.menu_shortcut_path.parent.parent)

        status = get_install_status(paths=p, current_executable=cur_exe, is_frozen=frozen)
        return InstallResult(
            ok=True,
            message=f"Installed {APP_NAME} ({mode_label}) into your desktop applications menu.",
            status=status,
            installed_executable=installed_target,
        )
    except Exception as exc:
        return InstallResult(ok=False, message=f"Installation failed: {exc}")


def uninstall_app(
    *,
    paths: InstallPaths | None = None,
    current_executable: Path | None = None,
    is_frozen: bool | None = None,
    refresh_caches: bool = True,
) -> InstallResult:
    """Uninstall GV Support Desk app files & shortcuts while strictly preserving user data."""
    p = paths or get_install_paths()
    frozen = IS_FROZEN if is_frozen is None else is_frozen
    cur_exe = current_executable or Path(sys.executable)

    try:
        for file_path in (
            p.menu_shortcut_path,
            p.desktop_shortcut_path,
            p.launcher_path if p.platform != "win32" else None,
            p.icon_svg_path,
            p.icon_png_path,
        ):
            if file_path is not None and file_path.exists():
                try:
                    file_path.unlink()
                except OSError:
                    pass

        if p.platform == "win32":
            _delete_windows_uninstall_registry()
            running_inside_install = frozen and _same_path(cur_exe.parent, p.install_dir)
            if p.install_dir.exists():
                if running_inside_install and sys.platform == "win32":
                    # Defer removing the locked running exe directory until process exits
                    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                        subprocess, "DETACHED_PROCESS", 0
                    )
                    subprocess.Popen(
                        [
                            "cmd.exe",
                            "/c",
                            f'ping 127.0.0.1 -n 3 > nul & rmdir /s /q "{p.install_dir}"',
                        ],
                        creationflags=creationflags,
                        close_fds=True,
                    )
                else:
                    shutil.rmtree(p.install_dir, ignore_errors=True)
        else:
            if p.install_dir.exists():
                shutil.rmtree(p.install_dir, ignore_errors=True)
            if refresh_caches:
                _refresh_linux_desktop_caches(p.menu_shortcut_path.parent.parent)

        status = get_install_status(paths=p, current_executable=cur_exe, is_frozen=frozen)
        return InstallResult(
            ok=True,
            message=f"Uninstalled {APP_NAME} app & shortcuts (your local database and sheet_sync/ data were preserved).",
            status=status,
        )
    except Exception as exc:
        return InstallResult(ok=False, message=f"Uninstall failed: {exc}")


def launch_installed_app(executable_path: Path) -> bool:
    """Spawn the installed desktop app as a detached process so the current process can exit."""
    try:
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            if executable_path.suffix.lower() == ".vbs":
                cmd = ["wscript.exe", str(executable_path)]
            else:
                cmd = [str(executable_path)]
            subprocess.Popen(
                cmd,
                cwd=str(executable_path.parent),
                creationflags=creationflags,
                close_fds=True,
            )
        else:
            subprocess.Popen(
                [str(executable_path)],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        return True
    except Exception:
        return False
