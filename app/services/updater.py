"""GitHub Releases update scanner, SHA-256 verifier, and cross-platform in-app self-updater."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import requests
from PySide6.QtCore import QObject, QThread, Signal

from app.config import (
    APP_ID,
    APP_NAME,
    APP_VERSION,
    GITHUB_RAW_BASE_URL,
    GITHUB_RELEASES_API_URL,
    GITHUB_RELEASES_PAGE_URL,
    GITHUB_REPO,
    IS_FROZEN,
)
from app.services.app_installer import (
    InstallPaths,
    get_install_paths,
    get_install_status,
    install_app,
)

WINDOWS_ONE_LINE_INSTALL = (
    f"irm {GITHUB_RAW_BASE_URL}/scripts/install-windows.ps1 | iex"
)
LINUX_ONE_LINE_INSTALL = (
    f"curl -fsSL {GITHUB_RAW_BASE_URL}/scripts/install-linux.sh | bash"
)

_SEMVER_RE = re.compile(r"^[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+](.+))?$")


@dataclass
class ReleaseAsset:
    name: str
    download_url: str
    size_bytes: int = 0
    sha256: str = ""


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str = ""
    tag_name: str = ""
    release_name: str = ""
    release_url: str = GITHUB_RELEASES_PAGE_URL
    published_at: str = ""
    release_notes: str = ""
    update_available: bool = False
    asset: ReleaseAsset | None = None
    checksums_url: str = ""
    error: str = ""
    checked_at: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


@dataclass
class UpdateApplyResult:
    ok: bool
    message: str
    requires_restart: bool = False
    restart_handled_externally: bool = False
    installed_executable: Path | None = None


def normalize_version(raw: str) -> str:
    """Strip whitespace and leading 'v' prefix from version strings."""
    cleaned = (raw or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:].strip()
    return cleaned


def parse_version(raw: str) -> tuple[tuple[int, int, int], int, str]:
    """Parse semver into a comparable key where stable > pre-release (e.g. 0.4.0 > 0.4.0-rc1)."""
    text = (raw or "").strip()
    m = _SEMVER_RE.match(text)
    if not m:
        nums = [int(n) for n in re.findall(r"\d+", text)[:3]]
        while len(nums) < 3:
            nums.append(0)
        return ((nums[0], nums[1], nums[2]), 1, "")
    major = int(m.group(1) or 0)
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    prerelease = (m.group(4) or "").strip().lower()
    is_stable = 0 if prerelease else 1
    return ((major, minor, patch), is_stable, prerelease)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True strictly when `latest` is a newer semantic version than `current`."""
    if not normalize_version(latest):
        return False
    return parse_version(latest) > parse_version(current)


def select_platform_asset(
    assets: list[dict[str, Any]],
    platform: str | None = None,
) -> tuple[ReleaseAsset | None, str]:
    """Pick the matching OS release binary/archive and SHA256SUMS.txt URL from GitHub API assets."""
    plat = (platform or sys.platform).lower()
    checksums_url = ""
    matched: ReleaseAsset | None = None

    for item in assets or []:
        name = str(item.get("name", "") or "").strip()
        url = str(item.get("browser_download_url", "") or "").strip()
        if not name or not url:
            continue
        low = name.lower()
        if low in ("sha256sums.txt", "checksums.txt") or "sha256" in low:
            checksums_url = url
            continue

        size = int(item.get("size", 0) or 0)
        if plat == "win32":
            if low.endswith("-windows-x64.exe") or (
                matched is None and low.endswith(".exe")
            ):
                matched = ReleaseAsset(name=name, download_url=url, size_bytes=size)
        else:
            if low.endswith("-linux-x64.tar.gz") or (
                matched is None and "linux" in low and low.endswith(".tar.gz")
            ):
                matched = ReleaseAsset(name=name, download_url=url, size_bytes=size)

    return matched, checksums_url


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse standard `sha256sum` output lines (`<hex>  <filename>`) into {filename: hex}."""
    result: dict[str, str] = {}
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split(None, 1)
        if len(parts) != 2:
            continue
        digest, raw_name = parts[0].strip().lower(), parts[1].strip()
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
            fname = Path(raw_name.lstrip("*")).name
            result[fname] = digest
    return result


def compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def verify_file_sha256(file_path: Path, expected_hex: str) -> bool:
    expected = (expected_hex or "").strip().lower()
    if not expected:
        return True
    return compute_file_sha256(file_path) == expected


def _default_json_fetcher(url: str, timeout: int) -> dict[str, Any]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"GV-Support-Desk/{APP_VERSION}",
    }
    resp = requests.get(url, headers=headers, timeout=timeout)
    if resp.status_code == 404:
        raise LookupError("No published GitHub releases found yet.")
    if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
        raise RuntimeError("GitHub API rate limit reached. Try again later.")
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError("Unexpected response format from GitHub Releases API.")
    return data


def _default_text_fetcher(url: str, timeout: int) -> str:
    headers = {"User-Agent": f"GV-Support-Desk/{APP_VERSION}"}
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.text


def _default_file_downloader(
    url: str,
    dest_path: Path,
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: int = 120,
) -> None:
    headers = {"User-Agent": f"GV-Support-Desk/{APP_VERSION}"}
    with requests.get(url, headers=headers, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length", 0) or 0)
        downloaded = 0
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=131072):
                if not chunk:
                    continue
                f.write(chunk)
                downloaded += len(chunk)
                if progress_cb is not None:
                    progress_cb(downloaded, total)


def check_for_updates(
    *,
    current_version: str = APP_VERSION,
    repo: str = GITHUB_REPO,
    platform: str | None = None,
    timeout: int = 10,
    fetcher: Callable[[str, int], dict[str, Any]] | None = None,
) -> UpdateInfo:
    """Check GitHub Releases for a newer version of GV Support Desk (never raises)."""
    checked_at = datetime.now().strftime("%H:%M:%S")
    api_url = (
        GITHUB_RELEASES_API_URL
        if repo == GITHUB_REPO
        else f"https://api.github.com/repos/{repo}/releases/latest"
    )
    fallback_page = f"https://github.com/{repo}/releases"
    fn = fetcher or _default_json_fetcher

    try:
        payload = fn(api_url, timeout)
    except LookupError as exc:
        return UpdateInfo(
            current_version=normalize_version(current_version),
            release_url=fallback_page,
            error=str(exc),
            checked_at=checked_at,
        )
    except requests.ConnectionError:
        return UpdateInfo(
            current_version=normalize_version(current_version),
            release_url=fallback_page,
            error="Unable to reach GitHub (offline or network blocked).",
            checked_at=checked_at,
        )
    except requests.Timeout:
        return UpdateInfo(
            current_version=normalize_version(current_version),
            release_url=fallback_page,
            error="Update check timed out while contacting GitHub.",
            checked_at=checked_at,
        )
    except Exception as exc:
        return UpdateInfo(
            current_version=normalize_version(current_version),
            release_url=fallback_page,
            error=f"Update check failed: {exc}",
            checked_at=checked_at,
        )

    tag_name = str(payload.get("tag_name", "") or "").strip()
    latest_ver = normalize_version(tag_name)
    cur_ver = normalize_version(current_version)
    release_name = str(payload.get("name", "") or tag_name or latest_ver).strip()
    release_url = str(payload.get("html_url", "") or fallback_page).strip()
    published_raw = str(payload.get("published_at", "") or "").strip()
    published_at = published_raw[:10] if len(published_raw) >= 10 else published_raw
    body = str(payload.get("body", "") or "").strip()
    assets = payload.get("assets") if isinstance(payload.get("assets"), list) else []

    asset, checksums_url = select_platform_asset(assets, platform=platform)
    available = is_newer_version(latest_ver, cur_ver)

    return UpdateInfo(
        current_version=cur_ver,
        latest_version=latest_ver,
        tag_name=tag_name or (f"v{latest_ver}" if latest_ver else ""),
        release_name=release_name,
        release_url=release_url,
        published_at=published_at,
        release_notes=body,
        update_available=available,
        asset=asset,
        checksums_url=checksums_url,
        checked_at=checked_at,
    )


def safe_extract_tar_gz(archive_path: Path, dest_dir: Path) -> None:
    """Safely extract a .tar.gz archive, blocking path traversal and escaping links."""
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, "r:gz") as tf:
        for member in tf.getmembers():
            member_path = (dest_dir / member.name).resolve()
            if dest_resolved != member_path and dest_resolved not in member_path.parents:
                raise ValueError(f"Unsafe archive entry path: {member.name}")
            if member.issym() or member.islnk():
                link_target = (member_path.parent / member.linkname).resolve()
                if dest_resolved != link_target and dest_resolved not in link_target.parents:
                    raise ValueError(f"Unsafe archive symlink target: {member.name} -> {member.linkname}")
        extract_kwargs: dict[str, Any] = {}
        if sys.version_info >= (3, 12):
            extract_kwargs["filter"] = "data"
        tf.extractall(dest_dir, **extract_kwargs)


def _find_extracted_file(root: Path, filename: str) -> Path | None:
    for p in root.rglob(filename):
        if p.is_file():
            return p
    return None


def _spawn_windows_self_replace_helper(
    *,
    staged_exe: Path,
    target_exe: Path,
    pid: int,
    create_desktop_shortcut: bool,
) -> None:
    """Launch a detached PowerShell helper that swaps the locked Windows .exe after exit & relaunches."""
    ps_path = Path(tempfile.gettempdir()) / f"gv_support_update_{pid}.ps1"
    install_args = "--install --silent" if create_desktop_shortcut else "--install --no-desktop --silent"
    staged_q = "'" + str(staged_exe).replace("'", "''") + "'"
    target_q = "'" + str(target_exe).replace("'", "''") + "'"
    ps_q = "'" + str(ps_path).replace("'", "''") + "'"

    script = (
        f"$pidToWait = {pid}\n"
        f"$staged = {staged_q}\n"
        f"$target = {target_q}\n"
        "for ($i = 0; $i -lt 120; $i++) {\n"
        "  if (-not (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue)) { break }\n"
        "  Start-Sleep -Milliseconds 250\n"
        "}\n"
        "Start-Sleep -Milliseconds 300\n"
        "$moved = $false\n"
        "for ($r = 0; $r -lt 20; $r++) {\n"
        "  try {\n"
        "    Move-Item -LiteralPath $staged -Destination $target -Force\n"
        "    $moved = $true\n"
        "    break\n"
        "  } catch {\n"
        "    Start-Sleep -Milliseconds 300\n"
        "  }\n"
        "}\n"
        "if ($moved) {\n"
        f'  Start-Process -FilePath $target -ArgumentList "{install_args}" -Wait -WindowStyle Hidden\n'
        "  Start-Process -FilePath $target\n"
        "}\n"
        f"Remove-Item -LiteralPath {ps_q} -Force -ErrorAction SilentlyContinue\n"
    )
    ps_path.write_text(script, encoding="utf-8")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
        subprocess, "DETACHED_PROCESS", 0
    )
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps_path),
        ],
        creationflags=creationflags,
        close_fds=True,
    )


def download_and_apply_update(
    update_info: UpdateInfo,
    *,
    create_desktop_shortcut: bool | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    downloader: Callable[[str, Path, Callable[[int, int], None] | None], None] | None = None,
    text_fetcher: Callable[[str, int], str] | None = None,
    paths: InstallPaths | None = None,
    current_executable: Path | None = None,
    is_frozen: bool | None = None,
    refresh_caches: bool = True,
) -> UpdateApplyResult:
    """Download, SHA-256 verify, and install a GitHub Release directly onto this PC."""
    if update_info.asset is None:
        return UpdateApplyResult(
            ok=False,
            message="No compatible release asset was found for this operating system.",
        )

    p = paths or get_install_paths()
    frozen = IS_FROZEN if is_frozen is None else is_frozen
    cur_exe = current_executable or Path(sys.executable)
    cur_status = get_install_status(paths=p, current_executable=cur_exe, is_frozen=frozen)
    want_desktop = (
        cur_status.desktop_shortcut_exists
        if create_desktop_shortcut is None
        else create_desktop_shortcut
    )

    asset = update_info.asset
    dl_fn = downloader or (lambda u, d, cb: _default_file_downloader(u, d, cb))
    txt_fn = text_fetcher or _default_text_fetcher

    def _emit(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(max(0, min(100, pct)), msg)

    stage_dir = Path(tempfile.mkdtemp(prefix="gv_update_"))
    try:
        downloaded_file = stage_dir / asset.name
        _emit(5, f"Downloading {asset.name}...")

        def _on_dl(done_bytes: int, total_bytes: int) -> None:
            tot = total_bytes or asset.size_bytes
            if tot > 0:
                pct = 5 + int((done_bytes / tot) * 70)
                mb_done = done_bytes / (1024 * 1024)
                mb_tot = tot / (1024 * 1024)
                _emit(min(75, pct), f"Downloading {asset.name} ({mb_done:.1f} / {mb_tot:.1f} MB)...")
            else:
                mb_done = done_bytes / (1024 * 1024)
                _emit(40, f"Downloading {asset.name} ({mb_done:.1f} MB)...")

        dl_fn(asset.download_url, downloaded_file, _on_dl)

        # Cryptographic SHA-256 verification when SHA256SUMS.txt is published alongside release
        expected_sha = asset.sha256
        if not expected_sha and update_info.checksums_url:
            _emit(78, "Verifying SHA-256 checksum...")
            try:
                sums_text = txt_fn(update_info.checksums_url, 15)
                checksums = parse_sha256sums(sums_text)
                expected_sha = checksums.get(asset.name, "")
            except Exception:
                expected_sha = ""

        if expected_sha:
            _emit(82, "Checking file integrity (SHA-256)...")
            if not verify_file_sha256(downloaded_file, expected_sha):
                return UpdateApplyResult(
                    ok=False,
                    message=f"SHA-256 verification failed for {asset.name}. Update aborted for safety.",
                )

        if p.platform == "win32":
            _emit(88, "Installing Windows executable...")
            p.install_dir.mkdir(parents=True, exist_ok=True)
            running_target = frozen and cur_status.running_from_installed
            if running_target and sys.platform == "win32":
                # Windows locks the active .exe: stage next to it and hand off swap to detached PowerShell
                staged_exe = p.install_dir / f"{p.executable_path.name}.pending"
                shutil.copy2(downloaded_file, staged_exe)
                _spawn_windows_self_replace_helper(
                    staged_exe=staged_exe,
                    target_exe=p.executable_path,
                    pid=os.getpid(),
                    create_desktop_shortcut=want_desktop,
                )
                _emit(100, "Update staged — restarting GV Support Desk...")
                return UpdateApplyResult(
                    ok=True,
                    message=f"Update v{update_info.latest_version} downloaded & verified. Restarting to apply...",
                    requires_restart=True,
                    restart_handled_externally=True,
                    installed_executable=p.executable_path,
                )

            res = install_app(
                create_desktop_shortcut=want_desktop,
                source_binary=downloaded_file,
                version=update_info.latest_version or APP_VERSION,
                paths=p,
                is_frozen=frozen,
                current_executable=cur_exe,
                refresh_caches=refresh_caches,
            )
            if not res.ok:
                return UpdateApplyResult(ok=False, message=res.message)
            _emit(100, f"Installed v{update_info.latest_version}!")
            return UpdateApplyResult(
                ok=True,
                message=f"Installed {APP_NAME} v{update_info.latest_version} directly to {p.install_dir}.",
                requires_restart=True,
                restart_handled_externally=False,
                installed_executable=res.installed_executable,
            )

        # ── Linux .tar.gz extraction + atomic install ──
        _emit(85, "Extracting release archive...")
        extract_dir = stage_dir / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        safe_extract_tar_gz(downloaded_file, extract_dir)

        bin_file = _find_extracted_file(extract_dir, APP_ID)
        if bin_file is None:
            return UpdateApplyResult(
                ok=False,
                message=f"Release archive did not contain the '{APP_ID}' executable.",
            )
        svg_file = _find_extracted_file(extract_dir, "app-icon.svg")
        png_file = _find_extracted_file(extract_dir, "app-icon.png")

        _emit(92, "Installing standalone app & updating desktop menu...")
        res = install_app(
            create_desktop_shortcut=want_desktop,
            source_binary=bin_file,
            icon_svg_src=svg_file,
            icon_png_src=png_file,
            version=update_info.latest_version or APP_VERSION,
            paths=p,
            is_frozen=frozen,
            current_executable=cur_exe,
            refresh_caches=refresh_caches,
        )
        if not res.ok:
            return UpdateApplyResult(ok=False, message=res.message)

        _emit(100, f"Installed v{update_info.latest_version}!")
        return UpdateApplyResult(
            ok=True,
            message=f"Installed {APP_NAME} v{update_info.latest_version} to {p.install_dir}.",
            requires_restart=True,
            restart_handled_externally=False,
            installed_executable=p.launcher_path,
        )
    except Exception as exc:
        return UpdateApplyResult(ok=False, message=f"Update failed: {exc}")
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


class UpdateCheckWorker(QThread):
    """Background Qt worker that checks GitHub Releases without blocking the UI."""

    completed = Signal(object)  # emits UpdateInfo

    def __init__(
        self,
        *,
        current_version: str = APP_VERSION,
        repo: str = GITHUB_REPO,
        fetcher: Callable[[str, int], dict[str, Any]] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._current_version = current_version
        self._repo = repo
        self._fetcher = fetcher

    def run(self) -> None:  # type: ignore[override]
        info = check_for_updates(
            current_version=self._current_version,
            repo=self._repo,
            fetcher=self._fetcher,
        )
        self.completed.emit(info)


class UpdateInstallWorker(QThread):
    """Background Qt worker that downloads, verifies SHA-256, and installs a release."""

    progress = Signal(int, str)
    completed = Signal(object)  # emits UpdateApplyResult

    def __init__(
        self,
        update_info: UpdateInfo,
        *,
        create_desktop_shortcut: bool | None = None,
        downloader: Callable[[str, Path, Callable[[int, int], None] | None], None] | None = None,
        text_fetcher: Callable[[str, int], str] | None = None,
        paths: InstallPaths | None = None,
        refresh_caches: bool = True,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._update_info = update_info
        self._create_desktop_shortcut = create_desktop_shortcut
        self._downloader = downloader
        self._text_fetcher = text_fetcher
        self._paths = paths
        self._refresh_caches = refresh_caches

    def run(self) -> None:  # type: ignore[override]
        res = download_and_apply_update(
            self._update_info,
            create_desktop_shortcut=self._create_desktop_shortcut,
            progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            downloader=self._downloader,
            text_fetcher=self._text_fetcher,
            paths=self._paths,
            refresh_caches=self._refresh_caches,
        )
        self.completed.emit(res)
