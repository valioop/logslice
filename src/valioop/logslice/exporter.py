"""Writers that turn matched log records into text, CSV, or an HTML report.

A record is first flattened to a plain ``{timestamp, level, message}`` row by
:func:`record_to_row`; every writer then works from those rows so the three
formats stay consistent. The HTML report is a single self-contained table whose
level cells are colour-coded (error red, warn amber, info blue, debug grey).
"""

from __future__ import annotations

import csv
import html
import io
from pathlib import Path
from typing import Any

from valioop.logslice.parser import LogRecord

__all__ = [
    "EXPORT_FORMATS",
    "export",
    "record_to_row",
    "to_csv",
    "to_html",
    "to_text",
]

EXPORT_FORMATS: tuple[str, ...] = ("text", "csv", "html")

_COLUMNS = ("timestamp", "level", "message")

# Level -> CSS colour for the HTML report.
_LEVEL_COLORS = {
    "error": "#c0392b",
    "warn": "#e67e22",
    "info": "#2980b9",
    "debug": "#7f8c8d",
}


def record_to_row(record: LogRecord) -> dict[str, Any]:
    """Flatten a :class:`LogRecord` to a serializable row."""
    return {
        "timestamp": record.timestamp.isoformat() if record.timestamp else "",
        "level": record.level or "",
        "message": record.message,
    }


def to_text(rows: list[dict[str, Any]]) -> str:
    """Render rows as one tab-trimmed line each (the default export)."""
    lines = []
    for row in rows:
        parts = [str(row.get(col, "")) for col in _COLUMNS]
        lines.append(" ".join(p for p in parts if p))
    return "\n".join(lines) + ("\n" if lines else "")


def to_csv(rows: list[dict[str, Any]]) -> str:
    """Render rows as CSV with a ``timestamp,level,message`` header."""
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=_COLUMNS, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({col: row.get(col, "") for col in _COLUMNS})
    return buffer.getvalue()


def to_html(rows: list[dict[str, Any]], *, title: str = "logslice report") -> str:
    """Render rows as a self-contained HTML report with colour-coded levels."""
    body_rows = []
    for row in rows:
        level = str(row.get("level", "")).lower()
        color = _LEVEL_COLORS.get(level, "#2c3e50")
        body_rows.append(
            "      <tr>"
            f'<td class="ts">{html.escape(str(row.get("timestamp", "")))}</td>'
            f'<td class="level" style="color:{color};font-weight:600">'
            f"{html.escape(str(row.get('level', '')))}</td>"
            f'<td class="msg">{html.escape(str(row.get("message", "")))}</td>'
            "</tr>"
        )
    table_body = "\n".join(body_rows)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #2c3e50; }}
  h1 {{ font-size: 1.25rem; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 0.9rem; }}
  th, td {{ text-align: left; padding: 0.4rem 0.6rem; border-bottom: 1px solid #eee; }}
  th {{ background: #f7f7f7; }}
  td.ts {{ white-space: nowrap; color: #7f8c8d; font-variant-numeric: tabular-nums; }}
  td.msg {{ font-family: ui-monospace, monospace; }}
</style>
</head>
<body>
<h1>{html.escape(title)} <small>({len(rows)} entries)</small></h1>
<table>
  <thead>
    <tr><th>Timestamp</th><th>Level</th><th>Message</th></tr>
  </thead>
  <tbody>
{table_body}
  </tbody>
</table>
</body>
</html>
"""


def render(rows: list[dict[str, Any]], fmt: str) -> str:
    """Render rows to a string in ``fmt`` (text/csv/html)."""
    fmt = fmt.lower()
    if fmt == "text":
        return to_text(rows)
    if fmt == "csv":
        return to_csv(rows)
    if fmt == "html":
        return to_html(rows)
    raise ValueError(
        f"Unsupported export format: {fmt!r}. Expected one of {', '.join(EXPORT_FORMATS)}."
    )


def export(rows: list[dict[str, Any]], fmt: str, output_path: str | Path) -> str:
    """Write ``rows`` to ``output_path`` in ``fmt`` and return the path."""
    path = Path(output_path)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(rows, fmt), encoding="utf-8")
    return str(path)
