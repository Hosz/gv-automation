"""Read-only Backlog Cases (.xlsx / .csv / clipboard) parser and Watch Folder service."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Sequence

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from app.db.models import CaseRecord, SheetCaseRow

_VALID_EXTS = {".xlsx", ".csv"}
_IGNORED_PREFIXES = ("~$", ".")
_IGNORED_SUFFIXES = (".part", ".crdownload", ".tmp", ".download")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_EXCEL_HYPERLINK_FORMULA_RE = re.compile(
    r'^\s*=\s*HYPERLINK\s*\(\s*"(https?://[^"]+)"', re.IGNORECASE
)
_FALLBACK_COL_LABELS: dict[int, str] = {
    4: "Ticket ID",
    8: "Issue Summary",
    10: "Reasoning",
    11: "Conclusion",
    14: "Situation (Col O)",
    25: "Known Outcome",
    42: "Reviewer Notes",
    47: "Next Action",
}


def extract_urls_from_text(text: str) -> list[str]:
    """Extract cleaned HTTP(S) URLs from arbitrary text in order of appearance."""
    seen: set[str] = set()
    out: list[str] = []
    for match in _URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(".,;:!?)]}>")
        if url and url.lower().startswith(("http://", "https://")) and url not in seen:
            seen.add(url)
            out.append(url)
    return out


class _HtmlTableLinkParser(HTMLParser):
    """Lightweight parser extracting per-cell text & all <a href='...'> URLs from Excel Online clipboard HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.text_rows: list[list[str]] = []
        self.link_rows: list[list[list[str]]] = []
        self._in_tr = False
        self._in_cell = False
        self._cur_text_row: list[str] = []
        self._cur_link_row: list[list[str]] = []
        self._cur_text_parts: list[str] = []
        self._cur_links: list[str] = []
        self._cur_colspan = 1

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "tr":
            self._in_tr = True
            self._cur_text_row = []
            self._cur_link_row = []
        elif t in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._cur_text_parts = []
            self._cur_links = []
            self._cur_colspan = 1
            for k, v in attrs:
                if k.lower() == "colspan" and v and v.isdigit():
                    self._cur_colspan = max(1, min(60, int(v)))
        elif t == "br" and self._in_cell:
            self._cur_text_parts.append("\n")
        elif t == "a" and self._in_cell:
            for k, v in attrs:
                if k.lower() == "href" and v and v.strip().lower().startswith(("http://", "https://")):
                    href = v.strip()
                    if href not in self._cur_links:
                        self._cur_links.append(href)
                    break

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_text_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            cell_txt = "".join(self._cur_text_parts).strip()
            self._cur_text_row.append(cell_txt)
            self._cur_link_row.append(list(self._cur_links))
            for _ in range(self._cur_colspan - 1):
                self._cur_text_row.append("")
                self._cur_link_row.append([])
            self._in_cell = False
            self._cur_text_parts = []
            self._cur_links = []
            self._cur_colspan = 1
        elif t == "tr" and self._in_tr:
            if any(self._cur_text_row) or any(self._cur_link_row):
                self.text_rows.append(self._cur_text_row)
                self.link_rows.append(self._cur_link_row)
            self._in_tr = False
            self._cur_text_row = []
            self._cur_link_row = []


def _extract_html_table(html_text: str) -> tuple[list[list[str]], list[list[list[str]]]]:
    if not html_text or "<tr" not in html_text.lower():
        return [], []
    parser = _HtmlTableLinkParser()
    try:
        parser.feed(html_text)
    except Exception:
        return [], []
    return parser.text_rows, parser.link_rows


@dataclass
class SheetSnapshot:
    source_path: Path | None = None
    source_label: str = "No spreadsheet loaded"
    loaded_at: str = ""
    rows: list[SheetCaseRow] = field(default_factory=list)
    error: str = ""
    is_remote: bool = False

    def open_rows(self) -> list[SheetCaseRow]:
        return [
            r
            for r in self.rows
            if r.case.case_state in {"Open", "In Progress", "Pending"}
        ]

    def find_open_by_ticket(self, ticket_id: str) -> list[SheetCaseRow]:
        key = (ticket_id or "").strip().lower()
        if not key or len(key) < 3:
            return []
        return [
            r
            for r in self.open_rows()
            if r.case.ticket_id.strip().lower() == key
        ]


def _cell_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        if val.hour == 0 and val.minute == 0 and val.second == 0:
            return val.strftime("%d/%m/%Y")
        return val.strftime("%d/%m/%Y %H:%M")
    if isinstance(val, date):
        return val.strftime("%d/%m/%Y")
    return str(val).strip()


def _find_header_row(matrix: Sequence[Sequence[str]]) -> tuple[int, dict[str, int]]:
    """Locate the Backlog Cases header row within the first 15 rows."""
    for idx, row in enumerate(matrix[:15]):
        norm = [c.strip().lower() for c in row]
        if "shift date" in norm and "ticket id" in norm:
            col_map = {name: i for i, name in enumerate(norm) if name}
            return idx, col_map
    return -1, {}


def _get_col(row: Sequence[str], col_map: dict[str, int], names: tuple[str, ...], fallback_idx: int) -> str:
    for n in names:
        idx = col_map.get(n)
        if idx is not None and idx < len(row):
            return row[idx].strip()
    if 0 <= fallback_idx < len(row):
        return row[fallback_idx].strip()
    return ""


def _parse_matrix(
    matrix: Sequence[Sequence[str]],
    *,
    assume_no_header: bool = False,
    hyperlinks_matrix: Sequence[Sequence[Any]] | None = None,
) -> list[SheetCaseRow]:
    if not matrix:
        return []

    if assume_no_header:
        header_idx, col_map = -1, {}
        idx_to_label: dict[int, str] = {}
        start_idx = 0
    else:
        header_idx, col_map = _find_header_row(matrix)
        idx_to_label = (
            {i: matrix[header_idx][i].strip() for i in range(len(matrix[header_idx])) if matrix[header_idx][i].strip()}
            if header_idx >= 0
            else {}
        )
        start_idx = header_idx + 1 if header_idx >= 0 else 0

    parsed: list[SheetCaseRow] = []
    for r_idx in range(start_idx, len(matrix)):
        row = matrix[r_idx]
        shift_date = _get_col(row, col_map, ("shift date",), 0)
        case_date = _get_col(row, col_map, ("case date",), 1)
        shift = _get_col(row, col_map, ("shift",), 2)
        team_member = _get_col(row, col_map, ("team member",), 3)
        ticket_id = _get_col(row, col_map, ("ticket id",), 4)
        case_type = _get_col(row, col_map, ("type",), 5)
        case_state = _get_col(row, col_map, ("case state",), 6)
        operator_name = _get_col(row, col_map, ("operator / customer",), 7)
        issue_summary = _get_col(row, col_map, ("issue summary (what was reported)",), 8)

        # Skip blank template rows (Backlog Cases has ~800 empty pre-formatted formula rows)
        if not any((shift_date, ticket_id, operator_name, issue_summary)):
            continue
        # Skip repeated header text if pasted
        if shift_date.lower() == "shift date" and ticket_id.lower() == "ticket id":
            continue

        actions_taken = _get_col(row, col_map, ("actions taken",), 9)
        reasoning = _get_col(row, col_map, ("reasoning (why you concluded this)",), 10)
        conclusion = _get_col(row, col_map, ("conclusion (reply sent or proposed)",), 11)
        escalated_to = _get_col(row, col_map, ("escalated to",), 12)
        recorded = _get_col(row, col_map, ("recorded in ticket and / or handover?",), 13)
        current_situation = _get_col(
            row, col_map, ("current ticket situation (live + in progress / pending)",), 14
        )
        est_res = _get_col(row, col_map, ("estimated resolution time",), 15)

        provider = _get_col(row, col_map, ("provider",), 16)
        id_inc = _get_col(row, col_map, ("session or round id included?",), 17)
        utc_inc = _get_col(row, col_map, ("time in utc included?",), 18)
        err_inc = _get_col(row, col_map, ("error text included?",), 19)
        ops_aff = _get_col(row, col_map, ("operators affected (number)",), 20)
        scope_chk = _get_col(
            row, col_map, ("scope checked? (other games, operators, show errors)",), 21
        )
        where_sits = _get_col(row, col_map, ("where the issue sits",), 22)
        money_inv = _get_col(row, col_map, ("money or balance involved?",), 23)
        amount_eur = _get_col(row, col_map, ("amount in eur (if money)",), 24)
        known_out = _get_col(row, col_map, ("known outcome (solved cases only)",), 25)

        row_check = _get_col(row, col_map, ("row check",), 26)
        reviewer_result = _get_col(row, col_map, ("result",), 40)
        first_failed = _get_col(row, col_map, ("first failed check",), 41)
        reviewer_notes = _get_col(
            row, col_map, ("reviewer notes (pattern)", "reviewer notes"), 42
        )

        priority = _get_col(row, col_map, ("priority",), 44)
        escalate_now = _get_col(row, col_map, ("escalate now?",), 45)
        why_unresolved = _get_col(row, col_map, ("why unresolved",), 46)
        next_action = _get_col(row, col_map, ("next action",), 47)
        fu_cust = _get_col(row, col_map, ("follow up with customer?",), 48)
        next_due = _get_col(row, col_map, ("next update due",), 49)
        owner = _get_col(row, col_map, ("owner of next step",), 50)
        last_upd = _get_col(row, col_map, ("last updated",), 51)
        fu_check = _get_col(row, col_map, ("follow-up check",), 53)

        case = CaseRecord(
            id=None,
            shift_date=shift_date,
            case_date=case_date,
            shift=shift or "19:00-03:00",
            team_member=team_member,
            ticket_id=ticket_id,
            case_type=case_type or "Live",
            case_state=case_state or "Open",
            operator_name=operator_name,
            issue_summary=issue_summary,
            actions_taken=actions_taken,
            reasoning=reasoning,
            conclusion=conclusion,
            escalated_to=escalated_to,
            recorded=recorded or "Yes",
            current_situation=current_situation,
            estimated_resolution_time=est_res,
            provider=provider,
            session_or_round_id_included=id_inc,
            time_in_utc_included=utc_inc,
            error_text_included=err_inc,
            operators_affected=ops_aff,
            scope_checked=scope_chk,
            where_issue_sits=where_sits,
            money_involved=money_inv,
            amount_eur=amount_eur,
            known_outcome=known_out,
            priority=priority or "Low",
            escalate_now=escalate_now or "No",
            why_unresolved=why_unresolved,
            next_action=next_action,
            follow_up_customer=fu_cust or "No",
            next_update_due=next_due,
            owner_next_step=owner or "Next shift",
            last_updated=last_upd,
        )
        # Collect both native Excel cell hyperlinks and inline HTTP(S) URLs on this row
        row_links: list[tuple[str, str]] = []
        seen_urls: set[str] = set()
        link_row = (
            hyperlinks_matrix[r_idx]
            if hyperlinks_matrix is not None and r_idx < len(hyperlinks_matrix)
            else None
        )
        max_c = max(len(row), len(link_row) if link_row is not None else 0)
        for c_idx in range(max_c):
            raw_lbl = idx_to_label.get(c_idx) or _FALLBACK_COL_LABELS.get(c_idx) or f"Column {c_idx + 1}"
            # Keep short readable label (strip verbose parenthetical hints)
            short_lbl = raw_lbl.split("(")[0].strip() or raw_lbl
            if link_row is not None and c_idx < len(link_row):
                raw_href = link_row[c_idx]
                href_list = raw_href if isinstance(raw_href, (list, tuple)) else ([raw_href] if raw_href else [])
                for item_href in href_list:
                    href = str(item_href or "").strip()
                    if href.lower().startswith(("http://", "https://")) and href not in seen_urls:
                        seen_urls.add(href)
                        row_links.append((short_lbl, href))
            if c_idx < len(row) and "http" in row[c_idx].lower():
                for u in extract_urls_from_text(row[c_idx]):
                    if u not in seen_urls:
                        seen_urls.add(u)
                        row_links.append((short_lbl, u))

        parsed.append(
            SheetCaseRow(
                excel_row_number=r_idx + 1,
                case=case,
                row_check=row_check,
                followup_check=fu_check,
                reviewer_result=reviewer_result,
                first_failed_check=first_failed,
                reviewer_notes=reviewer_notes,
                links=row_links,
            )
        )

    # Return newest-at-bottom reversed so most recent cases show first in UI
    return list(reversed(parsed))


def load_csv_file(path: Path) -> list[SheetCaseRow]:
    """Read a Backlog Cases CSV export in pure read-only mode."""
    raw_bytes = path.read_bytes()
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    matrix = [[c.strip() for c in row] for row in reader]
    return _parse_matrix(matrix)


def load_xlsx_file(path: Path) -> list[SheetCaseRow]:
    """Read a Backlog Cases .xlsx workbook in memory (zero file locks, 100% read-only) including cell & formula hyperlinks."""
    import openpyxl

    raw_bytes = path.read_bytes()
    # Load in memory with read_only=False so openpyxl exposes native cell.hyperlink targets
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=False, data_only=True)
    wb_formulas = None
    try:
        # Prefer worksheet containing 'case log' or 'backlog', or auto-detect header row
        target_ws = None
        for name in wb.sheetnames:
            low = name.lower()
            if "case log" in low or "backlog" in low or "cases" in low:
                target_ws = wb[name]
                break

        candidate_sheets = [target_ws] if target_ws is not None else []
        for name in wb.sheetnames:
            ws = wb[name]
            if ws not in candidate_sheets:
                candidate_sheets.append(ws)

        chosen_ws_name = ""
        chosen_matrix: list[list[str]] = []
        chosen_links: list[list[str]] = []
        for ws in candidate_sheets:
            matrix: list[list[str]] = []
            links_grid: list[list[str]] = []
            for row in ws.iter_rows(values_only=False):
                matrix.append([_cell_str(cell.value) for cell in row])
                row_hrefs: list[str] = []
                for cell in row:
                    hl = cell.hyperlink
                    target = ""
                    if hl is not None:
                        target = str(getattr(hl, "target", "") or "").strip()
                    row_hrefs.append(target)
                links_grid.append(row_hrefs)

            hdr_idx, _ = _find_header_row(matrix)
            if hdr_idx >= 0:
                chosen_ws_name = ws.title
                chosen_matrix = matrix
                chosen_links = links_grid
                break
            if not chosen_matrix and matrix:
                chosen_ws_name = ws.title
                chosen_matrix = matrix
                chosen_links = links_grid

        # Also extract =HYPERLINK("https://...", "Label") formula URLs if present in the chosen sheet
        if chosen_ws_name and chosen_links:
            try:
                wb_formulas = openpyxl.load_workbook(
                    io.BytesIO(raw_bytes), read_only=True, data_only=False
                )
                if chosen_ws_name in wb_formulas.sheetnames:
                    f_ws = wb_formulas[chosen_ws_name]
                    for r_i, f_row in enumerate(f_ws.iter_rows(values_only=True)):
                        if r_i >= len(chosen_links):
                            break
                        for c_i, f_val in enumerate(f_row):
                            if c_i >= len(chosen_links[r_i]) or chosen_links[r_i][c_i]:
                                continue
                            if isinstance(f_val, str) and "hyperlink" in f_val.lower():
                                m = _EXCEL_HYPERLINK_FORMULA_RE.match(f_val)
                                if m:
                                    chosen_links[r_i][c_i] = m.group(1).strip()
            except Exception:
                pass

        return _parse_matrix(chosen_matrix, hyperlinks_matrix=chosen_links)
    finally:
        wb.close()
        if wb_formulas is not None:
            wb_formulas.close()


def load_spreadsheet_file(path: Path) -> SheetSnapshot:
    """Load either .xlsx or .csv file into a SheetSnapshot without modifying the source file."""
    now_str = datetime.now().strftime("%H:%M:%S")
    try:
        ext = path.suffix.lower()
        if ext == ".csv":
            rows = load_csv_file(path)
        elif ext == ".xlsx":
            rows = load_xlsx_file(path)
        else:
            return SheetSnapshot(
                source_path=path,
                source_label=path.name,
                loaded_at=now_str,
                error=f"Unsupported file extension: {ext}",
            )
        return SheetSnapshot(
            source_path=path,
            source_label=path.name,
            loaded_at=now_str,
            rows=rows,
        )
    except Exception as exc:
        return SheetSnapshot(
            source_path=path,
            source_label=path.name,
            loaded_at=now_str,
            error=f"Failed reading {path.name}: {exc}",
        )


def parse_clipboard_tsv(tsv_text: str, *, html_text: str = "") -> SheetSnapshot:
    """Parse rows copied directly from Excel Online (Ctrl+C -> Quick Paste Sync), preserving HTML links."""
    now_str = datetime.now().strftime("%H:%M:%S")
    cleaned = (tsv_text or "").strip()
    html_text_rows, html_link_rows = _extract_html_table(html_text)

    if not cleaned and not html_text_rows:
        return SheetSnapshot(
            source_label="Clipboard",
            loaded_at=now_str,
            error="Clipboard is empty.",
        )

    # Prefer HTML table when it carries links & valid cells (guarantees 1:1 row alignment even with multiline cells)
    has_html_links = any(any(cell_links for cell_links in r) for r in html_link_rows)
    if html_text_rows and (has_html_links or not cleaned):
        matrix = html_text_rows
        links_grid: list[list[list[str]]] | None = html_link_rows if has_html_links else None
    else:
        reader = csv.reader(io.StringIO(cleaned), delimiter="\t")
        matrix = [[c.strip() for c in row] for row in reader]
        links_grid = html_link_rows if (has_html_links and len(html_link_rows) == len(matrix)) else None

    hdr_idx, _ = _find_header_row(matrix)
    rows = _parse_matrix(
        matrix,
        assume_no_header=(hdr_idx < 0),
        hyperlinks_matrix=links_grid,
    )
    if not rows:
        return SheetSnapshot(
            source_label="Clipboard",
            loaded_at=now_str,
            error="No valid Backlog Cases rows found in clipboard.",
        )
    return SheetSnapshot(
        source_path=None,
        source_label=f"Clipboard Sync ({len(rows)} rows)",
        loaded_at=now_str,
        rows=rows,
    )


def find_latest_spreadsheet(watch_dir: Path) -> Path | None:
    """Return the most recently modified .xlsx or .csv file inside watch_dir."""
    if not watch_dir.exists() or not watch_dir.is_dir():
        return None
    candidates: list[Path] = []
    for p in watch_dir.iterdir():
        if not p.is_file():
            continue
        name_low = p.name.lower()
        if name_low.startswith(_IGNORED_PREFIXES) or name_low.endswith(_IGNORED_SUFFIXES):
            continue
        if p.suffix.lower() in _VALID_EXTS:
            candidates.append(p)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


class SheetFolderWatcher(QObject):
    """Watches a local folder (default ./sheet_sync) and reloads the latest .xlsx/.csv automatically."""

    snapshotUpdated = Signal(object)  # emits SheetSnapshot

    def __init__(self, watch_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._watch_dir = Path(watch_dir)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._schedule_reload)
        self._watcher.fileChanged.connect(self._schedule_reload)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(450)
        self._debounce.timeout.connect(self.reload_now)

        self._current_file: Path | None = None
        self.snapshot = SheetSnapshot()
        self.set_watch_dir(self._watch_dir)

    @property
    def watch_dir(self) -> Path:
        return self._watch_dir

    def set_watch_dir(self, watch_dir: Path) -> None:
        self._watch_dir = Path(watch_dir)
        self._watch_dir.mkdir(parents=True, exist_ok=True)
        existing_dirs = self._watcher.directories()
        if existing_dirs:
            self._watcher.removePaths(existing_dirs)
        existing_files = self._watcher.files()
        if existing_files:
            self._watcher.removePaths(existing_files)
        self._watcher.addPath(str(self._watch_dir))
        self._current_file = None
        self.reload_now()

    def _schedule_reload(self) -> None:
        self._debounce.start()

    def reload_now(self) -> SheetSnapshot:
        latest = find_latest_spreadsheet(self._watch_dir)
        if latest is None:
            self.snapshot = SheetSnapshot(
                source_path=None,
                source_label=f"Watching {self._watch_dir.name}/ (drop .xlsx or .csv here)",
                loaded_at=datetime.now().strftime("%H:%M:%S"),
                rows=[],
            )
            self.snapshotUpdated.emit(self.snapshot)
            return self.snapshot

        # Keep QFileSystemWatcher subscribed to the active file for in-place saves
        if self._current_file != latest:
            old_files = self._watcher.files()
            if old_files:
                self._watcher.removePaths(old_files)
            self._watcher.addPath(str(latest))
            self._current_file = latest
        elif str(latest) not in self._watcher.files():
            # Atomic rename/save removes file watch; re-add it
            self._watcher.addPath(str(latest))

        self.snapshot = load_spreadsheet_file(latest)
        self.snapshotUpdated.emit(self.snapshot)
        return self.snapshot

    def load_from_clipboard(self, tsv_text: str, html_text: str = "") -> SheetSnapshot:
        snap = parse_clipboard_tsv(tsv_text, html_text=html_text)
        if not snap.error:
            self.snapshot = snap
            self.snapshotUpdated.emit(self.snapshot)
        return snap
