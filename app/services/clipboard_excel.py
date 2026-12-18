"""Excel Online clipboard formatter (Values-Only TSV preserving table styles, plus optional HTML) and Qt bridge."""

from __future__ import annotations

import csv
import html
import io
import re
from typing import Sequence

from app.db.models import CaseRecord

_NEWLINE_RUN_RE = re.compile(r"\s*\n+\s*")


def _normalize_cell(cell: object) -> str:
    if cell is None:
        return ""
    return str(cell).replace("\r\n", "\n").replace("\r", "\n")


def format_tsv_rows(rows: Sequence[Sequence[str]], *, single_line: bool = False) -> str:
    """Format rows as plain-text TSV (values only — preserves Excel Online table styles).

    - `single_line=False` (default): RFC-4180 TSV quoting cells with internal newlines so
      multi-paragraph replies stay in a single cell without injecting HTML formatting.
    - `single_line=True`: flattens internal newlines/tabs to single spaces for maximum
      compatibility in browser builds where multi-line plain-text paste splits rows.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    for row in rows:
        out_row: list[str] = []
        for cell in row:
            val = _normalize_cell(cell)
            if single_line:
                val = _NEWLINE_RUN_RE.sub(" ", val).replace("\t", " ").strip()
            out_row.append(val)
        writer.writerow(out_row)
    return buf.getvalue().rstrip("\n")


def format_html_table(rows: Sequence[Sequence[str]]) -> str:
    """Build an optional HTML table using `mso-data-placement:same-cell` for multi-line cells.

    Note: Pasting `text/html` into Excel Online with normal Ctrl+V can overwrite destination
    table styles/borders; prefer `tsv_only` (default) or paste values with Ctrl+Shift+V.
    """
    tr_chunks: list[str] = []
    for row in rows:
        td_chunks: list[str] = []
        for cell in row:
            escaped = html.escape(_normalize_cell(cell))
            escaped = escaped.replace("\n", '<br style="mso-data-placement:same-cell;">')
            td_chunks.append(f"<td>{escaped}</td>")
        tr_chunks.append("<tr>" + "".join(td_chunks) + "</tr>")

    return (
        '<html><head><meta charset="utf-8"></head>'
        "<body><table>" + "".join(tr_chunks) + "</table></body></html>"
    )


def build_excel_main_rows(
    cases: Sequence[CaseRecord], *, include_optional: bool = False
) -> list[list[str]]:
    """Build column blocks A-P (16 cols) or A-Z (26 cols), never touching protected AA-AR."""
    out: list[list[str]] = []
    for case in cases:
        row = case.mandatory_values()
        if include_optional:
            row = row + case.optional_values()
        out.append(row)
    return out


def build_excel_followup_rows(cases: Sequence[CaseRecord]) -> list[list[str]]:
    """Build Open-Case Follow-up block AS-AZ (8 cols)."""
    return [case.followup_values() for case in cases]


def copy_rows_to_clipboard(
    rows: Sequence[Sequence[str]], *, mode: str = "tsv_only"
) -> tuple[str, str]:
    """Copy rows to the Qt Wayland/X11 clipboard.

    Modes:
    - `tsv_only` (default): plain text RFC-4180 TSV ONLY (no `text/html` MIME), preserving
      all custom Excel Online table styles, borders, colors, fonts, and cell formats.
    - `tsv_single_line`: plain text TSV with internal cell newlines flattened to single spaces.
    - `html_and_tsv`: legacy dual `text/html` + `text/plain` clipboard payload.

    Returns `(tsv_text, html_text)` for inspection/testing.
    """
    single_line = mode == "tsv_single_line"
    tsv = format_tsv_rows(rows, single_line=single_line)
    html_str = format_html_table(rows)

    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QGuiApplication

    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        if mode == "html_and_tsv":
            mime = QMimeData()
            mime.setText(tsv)
            mime.setHtml(html_str)
            clipboard.setMimeData(mime)
        else:
            # Pure text/plain guarantees Excel Online pastes VALUES ONLY without resetting table styles.
            clipboard.setText(tsv)

    return tsv, html_str


def copy_plain_text(text: str) -> None:
    """Copy plain text (e.g., Teams reply, Handover, UTC timestamp) to clipboard."""
    from PySide6.QtGui import QGuiApplication

    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        clipboard.setText(text)
