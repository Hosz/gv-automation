"""Excel Online clipboard formatter (dual HTML Table + RFC-4180 TSV) and Qt clipboard bridge."""

from __future__ import annotations

import csv
import html
import io
from typing import Sequence

from app.db.models import CaseRecord


def format_tsv_rows(rows: Sequence[Sequence[str]]) -> str:
    """Format rows as RFC-4180 TSV, quoting cells containing newlines, tabs, or quotes."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    for row in rows:
        writer.writerow([str(cell) if cell is not None else "" for cell in row])
    return buf.getvalue().rstrip("\n")


def format_html_table(rows: Sequence[Sequence[str]]) -> str:
    """Build an Excel Online / Desktop compatible HTML table preserving multi-line cell breaks.

    Excel Online parses `<br style="mso-data-placement:same-cell;">` reliably inside `<td>`,
    keeping multi-paragraph replies (Column L - Conclusion) inside a single cell instead of
    splitting them across rows.
    """
    tr_chunks: list[str] = []
    for row in rows:
        td_chunks: list[str] = []
        for cell in row:
            text = str(cell) if cell is not None else ""
            escaped = html.escape(text).replace("\r\n", "\n").replace("\r", "\n")
            escaped = escaped.replace("\n", '<br style="mso-data-placement:same-cell;">')
            td_chunks.append(
                f'<td style="mso-number-format:\'\\@\';white-space:pre-wrap;">{escaped}</td>'
            )
        tr_chunks.append("<tr>" + "".join(td_chunks) + "</tr>")

    return (
        "<html><head><meta charset=\"utf-8\"></head>"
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
    rows: Sequence[Sequence[str]], *, mode: str = "html_and_tsv"
) -> tuple[str, str]:
    """Copy rows to the Qt Wayland/X11 clipboard using HTML + TSV (or TSV only).

    Returns `(tsv_text, html_text)` for inspection/testing.
    """
    tsv = format_tsv_rows(rows)
    html_str = format_html_table(rows)

    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QGuiApplication

    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        mime = QMimeData()
        mime.setText(tsv)
        if mode == "html_and_tsv":
            mime.setHtml(html_str)
        clipboard.setMimeData(mime)

    return tsv, html_str


def copy_plain_text(text: str) -> None:
    """Copy plain text (e.g., Teams reply, Handover, UTC timestamp) to clipboard."""
    from PySide6.QtGui import QGuiApplication

    clipboard = QGuiApplication.clipboard()
    if clipboard is not None:
        clipboard.setText(text)
