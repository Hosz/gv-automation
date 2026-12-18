"""Microsoft Graph OAuth 2.0 (MSAL) & Read-Only Excel Online Live Sync Service."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import os
import stat
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from app.config import MSAL_CACHE_PATH
from app.db.models import AppSettings
from app.services.sheet_sync import SheetSnapshot, _cell_str, _find_header_row, _parse_matrix

GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
# Least-privilege delegated read-only scopes (MSAL adds offline_access/openid automatically)
GRAPH_SCOPES = ["User.Read", "Files.Read.All"]


@dataclass
class ResolvedDriveItem:
    drive_id: str
    item_id: str
    name: str
    etag: str = ""
    ctag: str = ""
    last_modified: str = ""
    web_url: str = ""


@dataclass
class RemoteFetchResult:
    snapshot: SheetSnapshot
    content_hash: str
    worksheet_name: str = ""
    changed: bool = True
    item: ResolvedDriveItem | None = None


def encode_sharing_url(share_url: str) -> str:
    """Encode an Excel Online / SharePoint / OneDrive URL into a Microsoft Graph shareId."""
    cleaned = (share_url or "").strip()
    if not cleaned:
        raise ValueError("Excel Online sharing URL is empty.")
    if not cleaned.lower().startswith(("https://", "http://")):
        raise ValueError("Sharing URL must start with https://")
    b64 = base64.b64encode(cleaned.encode("utf-8")).decode("ascii")
    encoded = b64.rstrip("=").replace("/", "_").replace("+", "-")
    return f"u!{encoded}"


def normalize_authority(tenant_id: str) -> str:
    cleaned = (tenant_id or "").strip() or "common"
    if cleaned.lower().startswith("https://"):
        return cleaned.rstrip("/")
    return f"https://login.microsoftonline.com/{cleaned}"


def format_auth_error(raw_error: str, description: str = "") -> str:
    """Translate raw Entra ID / MSAL errors into clear, actionable guidance."""
    combined = f"{raw_error} {description}".strip()
    low = combined.lower()
    if any(k in low for k in ("aadsts65001", "aadsts90094", "admin_consent", "need admin approval")):
        return (
            "Corporate tenant requires IT admin approval (AADSTS90094/65001) to grant read-only "
            "'Files.Read.All' consent for this app. Ask IT to approve the Client ID, or continue using "
            "Watch Folder / Sync Clipboard."
        )
    if "aadsts700016" in low or "application with identifier" in low:
        return (
            "Azure Application (Client) ID not found in this tenant (AADSTS700016). "
            "Verify your Client ID and set Tenant to 'common' or your corporate Tenant ID."
        )
    if "aadsts50011" in low or "redirect_uri" in low:
        return (
            "Redirect URI mismatch (AADSTS50011). In Azure Entra ID -> Authentication, add "
            "'http://localhost' under 'Mobile and desktop applications'."
        )
    if "aadsts7000218" in low or "allowpublicclient" in low:
        return (
            "Public client flow disabled in Entra ID (AADSTS7000218). Enable "
            "'Allow public client flows = Yes' in Azure Entra ID -> Authentication."
        )
    return description.strip() or raw_error.strip() or "Microsoft authentication failed."


def format_graph_http_error(status_code: int, payload: Any) -> str:
    """Extract a readable message from a Microsoft Graph HTTP error response."""
    err_code = ""
    err_msg = ""
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            err_code = str(err.get("code", "") or "")
            err_msg = str(err.get("message", "") or "")
        elif err:
            err_msg = str(err)
    elif isinstance(payload, str):
        err_msg = payload[:240]

    if status_code == 401:
        return "Microsoft session expired (401). Please click 'Sign in with Microsoft' again."
    if status_code == 403:
        return (
            f"Access denied by Microsoft Graph (403 {err_code}). Verify you have access to the workbook "
            "and 'Files.Read.All' permission is granted."
        )
    if status_code == 404:
        return (
            f"Workbook or worksheet not found (404 {err_code}). Re-copy the Excel Online link from your browser."
        )
    if status_code == 429:
        return "Microsoft Graph rate limit reached (429). Polling will automatically retry on the next interval."
    detail = f"{err_code}: {err_msg}".strip(": ")
    return f"Microsoft Graph error ({status_code}): {detail or 'Unexpected response'}"


def _matrix_fingerprint(matrix: list[list[str]]) -> str:
    h = hashlib.sha256()
    for row in matrix:
        if any(cell.strip() for cell in row):
            h.update("\x1f".join(c.strip() for c in row).encode("utf-8", errors="replace"))
            h.update(b"\n")
    return h.hexdigest()[:24]


def _normalize_graph_matrix(raw_rows: Any) -> list[list[str]]:
    if not isinstance(raw_rows, list):
        return []
    out: list[list[str]] = []
    for row in raw_rows:
        if isinstance(row, list):
            out.append([_cell_str(cell) for cell in row])
    return out


def _parse_xlsx_bytes(raw_bytes: bytes, preferred_sheet_name: str = "") -> tuple[list[list[str]], str]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        chosen_ws = None
        pref = preferred_sheet_name.strip().lower()
        if pref:
            for name in wb.sheetnames:
                if name.strip().lower() == pref:
                    chosen_ws = wb[name]
                    break
        if chosen_ws is None:
            for name in wb.sheetnames:
                low = name.lower()
                if "case log" in low or "backlog" in low or "cases" in low:
                    chosen_ws = wb[name]
                    break

        candidates = [chosen_ws] if chosen_ws is not None else []
        for name in wb.sheetnames:
            ws = wb[name]
            if ws not in candidates:
                candidates.append(ws)

        chosen_matrix: list[list[str]] = []
        chosen_name = ""
        for ws in candidates:
            matrix = [[_cell_str(c) for c in row] for row in ws.iter_rows(values_only=True)]
            hdr_idx, _ = _find_header_row(matrix)
            if hdr_idx >= 0:
                return matrix, ws.title
            if not chosen_matrix and matrix:
                chosen_matrix = matrix
                chosen_name = ws.title
        return chosen_matrix, chosen_name
    finally:
        wb.close()


def _parse_csv_bytes(raw_bytes: bytes) -> list[list[str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))]


class GraphBackend(Protocol):
    """Testable abstraction for MSAL OAuth + Microsoft Graph Excel Online read-only operations."""

    def get_cached_account_email(self, client_id: str, tenant_id: str) -> str: ...

    def sign_in_interactive(self, client_id: str, tenant_id: str) -> tuple[str, str]:
        """Interactive browser login. Returns (access_token, account_email)."""
        ...

    def acquire_token_silent(self, client_id: str, tenant_id: str) -> tuple[str, str]:
        """Silent cached/refresh token acquisition. Returns (access_token, account_email)."""
        ...

    def sign_out(self, client_id: str, tenant_id: str) -> None: ...

    def fetch_sheet_snapshot(
        self,
        access_token: str,
        share_url: str,
        *,
        preferred_sheet_name: str = "",
        cached_item: ResolvedDriveItem | None = None,
        last_content_hash: str = "",
    ) -> RemoteFetchResult: ...


class MSALGraphBackend:
    """Production MSAL PublicClientApplication + Microsoft Graph REST client (100% read-only)."""

    def __init__(self, cache_path: Path | None = None, timeout_seconds: int = 25) -> None:
        self._cache_path = Path(cache_path) if cache_path is not None else MSAL_CACHE_PATH
        self._timeout = timeout_seconds

    def _load_cache(self):
        import msal

        cache = msal.SerializableTokenCache()
        if self._cache_path.is_file():
            try:
                cache.deserialize(self._cache_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return cache

    def _save_cache(self, cache) -> None:
        if not cache.has_state_changed:
            return
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache_path.write_text(cache.serialize(), encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(self._cache_path, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass

    def _build_app(self, client_id: str, tenant_id: str, cache):
        import msal

        cid = (client_id or "").strip()
        if not cid:
            raise ValueError(
                "Azure Application (Client) ID is required. Configure it in Scenarios & Settings -> Excel Online."
            )
        return msal.PublicClientApplication(
            client_id=cid,
            authority=normalize_authority(tenant_id),
            token_cache=cache,
        )

    @staticmethod
    def _account_label(account: dict[str, Any] | None, result: dict[str, Any] | None = None) -> str:
        if account and account.get("username"):
            return str(account["username"])
        if result:
            claims = result.get("id_token_claims") or {}
            for key in ("preferred_username", "upn", "email", "name"):
                if claims.get(key):
                    return str(claims[key])
        return "Microsoft Account"

    def get_cached_account_email(self, client_id: str, tenant_id: str) -> str:
        if not (client_id or "").strip() or not self._cache_path.is_file():
            return ""
        try:
            cache = self._load_cache()
            app = self._build_app(client_id, tenant_id, cache)
            accounts = app.get_accounts()
            return self._account_label(accounts[0]) if accounts else ""
        except Exception:
            return ""

    def sign_in_interactive(self, client_id: str, tenant_id: str) -> tuple[str, str]:
        cache = self._load_cache()
        app = self._build_app(client_id, tenant_id, cache)
        result = app.acquire_token_interactive(
            scopes=GRAPH_SCOPES,
            prompt="select_account",
            timeout=180,
        )
        self._save_cache(cache)
        if not isinstance(result, dict) or "access_token" not in result:
            err = str(result.get("error", "")) if isinstance(result, dict) else "auth_error"
            desc = str(result.get("error_description", "")) if isinstance(result, dict) else ""
            raise RuntimeError(format_auth_error(err, desc))
        accounts = app.get_accounts()
        email = self._account_label(accounts[0] if accounts else None, result)
        return str(result["access_token"]), email

    def acquire_token_silent(self, client_id: str, tenant_id: str) -> tuple[str, str]:
        cache = self._load_cache()
        app = self._build_app(client_id, tenant_id, cache)
        accounts = app.get_accounts()
        if not accounts:
            raise RuntimeError("Not signed in to Microsoft 365. Click 'Sign in with Microsoft' first.")
        result = app.acquire_token_silent(GRAPH_SCOPES, account=accounts[0])
        self._save_cache(cache)
        if not isinstance(result, dict) or "access_token" not in result:
            err = str(result.get("error", "")) if isinstance(result, dict) else "silent_failed"
            desc = str(result.get("error_description", "")) if isinstance(result, dict) else ""
            raise RuntimeError(format_auth_error(err, desc))
        return str(result["access_token"]), self._account_label(accounts[0], result)

    def sign_out(self, client_id: str, tenant_id: str) -> None:
        if (client_id or "").strip():
            try:
                cache = self._load_cache()
                app = self._build_app(client_id, tenant_id, cache)
                for acc in app.get_accounts():
                    app.remove_account(acc)
                self._save_cache(cache)
            except Exception:
                pass
        if self._cache_path.is_file():
            try:
                self._cache_path.unlink()
            except OSError:
                pass

    def _graph_get_json(self, access_token: str, path_or_url: str) -> dict[str, Any]:
        import requests

        url = path_or_url if path_or_url.startswith("https://") else f"{GRAPH_BASE_URL}{path_or_url}"
        resp = requests.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            timeout=self._timeout,
        )
        try:
            payload = resp.json()
        except ValueError:
            payload = resp.text
        if resp.status_code >= 400:
            raise RuntimeError(format_graph_http_error(resp.status_code, payload))
        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected non-JSON response from Microsoft Graph.")
        return payload

    def _graph_get_bytes(self, access_token: str, path_or_url: str) -> bytes:
        import requests

        url = path_or_url if path_or_url.startswith("https://") else f"{GRAPH_BASE_URL}{path_or_url}"
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=max(self._timeout, 40),
        )
        if resp.status_code >= 400:
            try:
                payload = resp.json()
            except ValueError:
                payload = resp.text
            raise RuntimeError(format_graph_http_error(resp.status_code, payload))
        return resp.content

    def _resolve_drive_item(self, access_token: str, share_url: str) -> ResolvedDriveItem:
        share_id = encode_sharing_url(share_url)
        data = self._graph_get_json(
            access_token,
            f"/shares/{share_id}/driveItem?$select=id,name,eTag,cTag,lastModifiedDateTime,parentReference,webUrl",
        )
        parent = data.get("parentReference") or {}
        drive_id = str(parent.get("driveId", "") or "")
        item_id = str(data.get("id", "") or "")
        if not drive_id or not item_id:
            raise RuntimeError("Resolved SharePoint/OneDrive item is missing driveId or itemId.")
        return ResolvedDriveItem(
            drive_id=drive_id,
            item_id=item_id,
            name=str(data.get("name", "Backlog Cases.xlsx") or "Backlog Cases.xlsx"),
            etag=str(data.get("eTag", "") or ""),
            ctag=str(data.get("cTag", "") or ""),
            last_modified=str(data.get("lastModifiedDateTime", "") or ""),
            web_url=str(data.get("webUrl", "") or ""),
        )

    def _read_via_workbook_api(
        self,
        access_token: str,
        item: ResolvedDriveItem,
        preferred_sheet_name: str,
    ) -> tuple[list[list[str]], str]:
        ws_payload = self._graph_get_json(
            access_token,
            f"/drives/{item.drive_id}/items/{item.item_id}/workbook/worksheets?$select=id,name,visibility",
        )
        sheets = ws_payload.get("value") or []
        visible = [s for s in sheets if str(s.get("visibility", "Visible")).lower() != "veryhidden"]
        if not visible:
            visible = list(sheets)
        if not visible:
            raise RuntimeError("No worksheets found inside the Excel Online workbook.")

        ordered: list[dict[str, Any]] = []
        pref = preferred_sheet_name.strip().lower()
        if pref:
            ordered.extend(s for s in visible if str(s.get("name", "")).strip().lower() == pref)
        for s in visible:
            low = str(s.get("name", "")).lower()
            if s not in ordered and ("case log" in low or "backlog" in low or "cases" in low):
                ordered.append(s)
        for s in visible:
            if s not in ordered:
                ordered.append(s)

        fallback_matrix: list[list[str]] = []
        fallback_name = ""
        for ws in ordered[:5]:
            ws_id = urllib.parse.quote(str(ws.get("id", "")), safe="")
            ws_name = str(ws.get("name", "Sheet1"))
            rng = self._graph_get_json(
                access_token,
                f"/drives/{item.drive_id}/items/{item.item_id}/workbook/worksheets('{ws_id}')/usedRange(valuesOnly=true)?$select=text,values",
            )
            raw_grid = rng.get("text") if rng.get("text") else rng.get("values")
            matrix = _normalize_graph_matrix(raw_grid)
            hdr_idx, _ = _find_header_row(matrix)
            if hdr_idx >= 0:
                return matrix, ws_name
            if not fallback_matrix and matrix:
                fallback_matrix = matrix
                fallback_name = ws_name
            if pref and ws_name.strip().lower() == pref:
                return matrix, ws_name

        return fallback_matrix, fallback_name

    def fetch_sheet_snapshot(
        self,
        access_token: str,
        share_url: str,
        *,
        preferred_sheet_name: str = "",
        cached_item: ResolvedDriveItem | None = None,
        last_content_hash: str = "",
    ) -> RemoteFetchResult:
        item = cached_item
        if item is None:
            item = self._resolve_drive_item(access_token, share_url)

        is_csv = item.name.lower().endswith(".csv")
        matrix: list[list[str]] = []
        ws_name = ""

        if is_csv:
            raw = self._graph_get_bytes(
                access_token, f"/drives/{item.drive_id}/items/{item.item_id}/content"
            )
            matrix = _parse_csv_bytes(raw)
        else:
            try:
                matrix, ws_name = self._read_via_workbook_api(
                    access_token, item, preferred_sheet_name
                )
            except Exception as wb_exc:
                # Fallback to read-only binary stream download if Workbook API is unavailable/throttled
                if "401" in str(wb_exc) or "403" in str(wb_exc) or "404" in str(wb_exc):
                    raise
                raw = self._graph_get_bytes(
                    access_token, f"/drives/{item.drive_id}/items/{item.item_id}/content"
                )
                matrix, ws_name = _parse_xlsx_bytes(raw, preferred_sheet_name=preferred_sheet_name)

        content_hash = _matrix_fingerprint(matrix)
        changed = content_hash != last_content_hash
        rows = _parse_matrix(matrix)
        sheet_suffix = f" ({ws_name})" if ws_name else ""
        snap = SheetSnapshot(
            source_path=None,
            source_label=f"Excel Online: {item.name}{sheet_suffix}",
            loaded_at=datetime.now().strftime("%H:%M:%S"),
            rows=rows,
            is_remote=True,
        )
        return RemoteFetchResult(
            snapshot=snap,
            content_hash=content_hash,
            worksheet_name=ws_name,
            changed=changed,
            item=item,
        )


class _SignInWorker(QThread):
    finishedAuth = Signal(bool, str, str)  # ok, account_email, error_msg

    def __init__(
        self,
        backend: GraphBackend,
        client_id: str,
        tenant_id: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._client_id = client_id
        self._tenant_id = tenant_id

    def run(self) -> None:  # type: ignore[override]
        try:
            _token, email = self._backend.sign_in_interactive(self._client_id, self._tenant_id)
            self.finishedAuth.emit(True, email, "")
        except Exception as exc:
            self.finishedAuth.emit(False, "", str(exc))


class _SyncWorker(QThread):
    finishedSync = Signal(bool, object, str, str)  # ok, RemoteFetchResult|None, account_email, error_msg

    def __init__(
        self,
        backend: GraphBackend,
        client_id: str,
        tenant_id: str,
        share_url: str,
        preferred_sheet_name: str,
        cached_item: ResolvedDriveItem | None,
        last_content_hash: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._backend = backend
        self._client_id = client_id
        self._tenant_id = tenant_id
        self._share_url = share_url
        self._preferred_sheet_name = preferred_sheet_name
        self._cached_item = cached_item
        self._last_content_hash = last_content_hash

    def run(self) -> None:  # type: ignore[override]
        try:
            token, email = self._backend.acquire_token_silent(self._client_id, self._tenant_id)
            res = self._backend.fetch_sheet_snapshot(
                token,
                self._share_url,
                preferred_sheet_name=self._preferred_sheet_name,
                cached_item=self._cached_item,
                last_content_hash=self._last_content_hash,
            )
            self.finishedSync.emit(True, res, email, "")
        except Exception as exc:
            self.finishedSync.emit(False, None, "", str(exc))


class ExcelGraphService(QObject):
    """Coordinates Microsoft 365 OAuth sign-in and background read-only Excel Online polling."""

    authStateChanged = Signal(bool, str)  # connected, account_email
    syncStarted = Signal(bool)  # is_manual
    snapshotReady = Signal(object, bool, bool)  # SheetSnapshot, content_changed, is_manual
    syncError = Signal(str, bool)  # error_message, is_manual

    def __init__(
        self,
        settings: AppSettings,
        *,
        backend: GraphBackend | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._backend: GraphBackend = backend or MSALGraphBackend()
        self._connected = False
        self._account_email = ""
        self._cached_item: ResolvedDriveItem | None = None
        self._cached_share_url = ""
        self._last_content_hash = ""
        self._last_manual = False

        self._auth_worker: _SignInWorker | None = None
        self._sync_worker: _SyncWorker | None = None

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_poll_tick)

        self.restore_cached_session()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def account_email(self) -> str:
        return self._account_email

    @property
    def is_polling(self) -> bool:
        return self._poll_timer.isActive()

    def is_configured(self) -> bool:
        return bool(self._settings.excel_client_id.strip() and self._settings.excel_share_url.strip())

    def update_settings(self, settings: AppSettings) -> None:
        prev_url = (self._settings.excel_share_url or "").strip()
        prev_cid = (self._settings.excel_client_id or "").strip()
        prev_tenant = (self._settings.excel_tenant_id or "").strip()
        self._settings = settings

        if (settings.excel_share_url or "").strip() != prev_url:
            self._cached_item = None
            self._last_content_hash = ""
        if (
            (settings.excel_client_id or "").strip() != prev_cid
            or (settings.excel_tenant_id or "").strip() != prev_tenant
        ):
            self._cached_item = None
            self._last_content_hash = ""
            self.restore_cached_session()

        self._reconfigure_timer()

    def restore_cached_session(self) -> bool:
        email = self._backend.get_cached_account_email(
            self._settings.excel_client_id, self._settings.excel_tenant_id
        )
        self._connected = bool(email)
        self._account_email = email
        self._reconfigure_timer()
        return self._connected

    def _reconfigure_timer(self) -> None:
        interval_sec = max(10, int(self._settings.excel_poll_interval_sec or 30))
        self._poll_timer.setInterval(interval_sec * 1000)
        if self._connected and self._settings.excel_poll_enabled and self.is_configured():
            if not self._poll_timer.isActive():
                self._poll_timer.start()
        else:
            self._poll_timer.stop()

    def sign_in_interactive(self) -> None:
        if self._auth_worker is not None and self._auth_worker.isRunning():
            return
        cid = (self._settings.excel_client_id or "").strip()
        if not cid:
            self.syncError.emit(
                "Enter your Azure Application (Client) ID first in Scenarios & Settings -> Excel Online.",
                True,
            )
            return
        self._auth_worker = _SignInWorker(
            self._backend, cid, self._settings.excel_tenant_id, self
        )
        self._auth_worker.finishedAuth.connect(self._on_sign_in_done)
        self._auth_worker.start()

    def _on_sign_in_done(self, ok: bool, email: str, error_msg: str) -> None:
        if not ok:
            self._connected = False
            self._account_email = ""
            self._reconfigure_timer()
            self.authStateChanged.emit(False, "")
            self.syncError.emit(error_msg, True)
            return

        self._connected = True
        self._account_email = email
        self._reconfigure_timer()
        self.authStateChanged.emit(True, email)
        if (self._settings.excel_share_url or "").strip():
            self.sync_now(manual=True)

    def sign_out(self) -> None:
        self._poll_timer.stop()
        self._backend.sign_out(self._settings.excel_client_id, self._settings.excel_tenant_id)
        self._connected = False
        self._account_email = ""
        self._cached_item = None
        self._last_content_hash = ""
        self.authStateChanged.emit(False, "")

    def _on_poll_tick(self) -> None:
        self.sync_now(manual=False)

    def sync_now(self, *, manual: bool = True) -> None:
        if self._sync_worker is not None and self._sync_worker.isRunning():
            return
        cid = (self._settings.excel_client_id or "").strip()
        share_url = (self._settings.excel_share_url or "").strip()
        if not cid or not share_url:
            if manual:
                self.syncError.emit(
                    "Configure Azure Client ID and the Excel Online sharing link before syncing.",
                    True,
                )
            return
        if share_url != self._cached_share_url:
            self._cached_item = None
            self._cached_share_url = share_url

        self._last_manual = manual
        self.syncStarted.emit(manual)
        self._sync_worker = _SyncWorker(
            self._backend,
            cid,
            self._settings.excel_tenant_id,
            share_url,
            self._settings.excel_sheet_name,
            self._cached_item,
            self._last_content_hash,
            self,
        )
        self._sync_worker.finishedSync.connect(self._on_sync_done)
        self._sync_worker.start()

    def _on_sync_done(
        self,
        ok: bool,
        result_obj: object,
        email: str,
        error_msg: str,
    ) -> None:
        manual = self._last_manual
        if not ok or not isinstance(result_obj, RemoteFetchResult):
            if "401" in error_msg or "not signed in" in error_msg.lower():
                self._connected = False
                self._reconfigure_timer()
                self.authStateChanged.emit(False, "")
            self.syncError.emit(error_msg or "Failed to sync Excel Online.", manual)
            return

        if email and (not self._connected or email != self._account_email):
            self._connected = True
            self._account_email = email
            self._reconfigure_timer()
            self.authStateChanged.emit(True, email)

        if result_obj.item is not None:
            self._cached_item = result_obj.item
        self._last_content_hash = result_obj.content_hash
        self.snapshotReady.emit(result_obj.snapshot, result_obj.changed, manual)

    def shutdown(self) -> None:
        self._poll_timer.stop()
        for worker in (self._auth_worker, self._sync_worker):
            if worker is not None and worker.isRunning():
                worker.wait(800)
