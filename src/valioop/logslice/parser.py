"""Streaming parsers for JSON Lines and plain-text log files.

The parser never materializes the whole input: it consumes an iterable of raw
lines (a file handle, ``sys.stdin``, or any generator) and yields one
:class:`LogRecord` at a time. Format detection is per line, so a file that mixes
JSON objects and plain text still parses cleanly — each line is tried as JSON
first and falls back to a regex-based plain-text parse.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from valioop.logslice.timeparse import parse_timestamp

__all__ = ["LogRecord", "detect_format", "parse_line", "parse_stream"]

# Common keys that hold the timestamp / level / message in JSON logs, in order
# of preference. Matching is case-insensitive against the actual JSON keys.
_TIMESTAMP_KEYS = ("timestamp", "time", "ts", "@timestamp", "asctime", "datetime")
_LEVEL_KEYS = ("level", "lvl", "severity", "levelname", "loglevel")
_MESSAGE_KEYS = ("message", "msg", "text", "event")

# Plain-text line: optional leading ISO-8601-ish timestamp, then an optional
# bracketed or bare level token, then the remaining message. Kept deliberately
# permissive — anything that does not match still becomes a message-only record.
_PLAIN_RE = re.compile(
    r"""^\s*
    (?:(?P<timestamp>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+)?
    (?:[\[\(]?\s*(?P<level>TRACE|DEBUG|INFO|INFORMATION|WARN|WARNING|ERROR|ERR|FATAL|CRITICAL)\s*[\]\)]?\s+)?
    (?P<message>.*)$
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Canonical level names the rest of the tool filters on.
_LEVEL_ALIASES = {
    "trace": "debug",
    "debug": "debug",
    "info": "info",
    "information": "info",
    "warn": "warn",
    "warning": "warn",
    "error": "error",
    "err": "error",
    "fatal": "error",
    "critical": "error",
}


@dataclass(frozen=True, slots=True)
class LogRecord:
    """One parsed log entry.

    ``raw`` is always the original line (minus the trailing newline) so that
    regex include/exclude filters and text export can fall back to it. ``fields``
    holds any extra structured keys from a JSON line.
    """

    raw: str
    message: str
    level: str | None = None
    timestamp: datetime | None = None
    line_no: int = 0
    fields: dict[str, Any] = field(default_factory=dict)


def normalize_level(value: Any) -> str | None:
    """Map a raw level token to one of debug/info/warn/error, or ``None``."""
    if value is None:
        return None
    return _LEVEL_ALIASES.get(str(value).strip().lower())


def _first_key(obj: dict[str, Any], candidates: tuple[str, ...]) -> Any:
    """Return the value of the first matching key (case-insensitive)."""
    lowered = {k.lower(): k for k in obj}
    for candidate in candidates:
        actual = lowered.get(candidate)
        if actual is not None:
            return obj[actual]
    return None


def detect_format(line: str) -> str:
    """Classify a single line as ``"json"`` or ``"text"``."""
    stripped = line.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            json.loads(stripped)
        except ValueError:
            return "text"
        return "json"
    return "text"


def _parse_json_line(stripped: str, raw: str, line_no: int) -> LogRecord:
    obj = json.loads(stripped)
    if not isinstance(obj, dict):
        # A bare JSON scalar/array — treat the whole thing as a message.
        return LogRecord(raw=raw, message=stripped, line_no=line_no)

    ts_raw = _first_key(obj, _TIMESTAMP_KEYS)
    level = normalize_level(_first_key(obj, _LEVEL_KEYS))
    message = _first_key(obj, _MESSAGE_KEYS)

    used = set()
    for group in (_TIMESTAMP_KEYS, _LEVEL_KEYS, _MESSAGE_KEYS):
        lowered = {k.lower(): k for k in obj}
        for candidate in group:
            if candidate in lowered:
                used.add(lowered[candidate])
                break
    extra = {k: v for k, v in obj.items() if k not in used}

    return LogRecord(
        raw=raw,
        message="" if message is None else str(message),
        level=level,
        timestamp=parse_timestamp(ts_raw) if ts_raw is not None else None,
        line_no=line_no,
        fields=extra,
    )


def _parse_text_line(raw: str, line_no: int) -> LogRecord:
    match = _PLAIN_RE.match(raw)
    if match is None:  # pragma: no cover - the regex always matches
        return LogRecord(raw=raw, message=raw.strip(), line_no=line_no)
    ts_raw = match.group("timestamp")
    return LogRecord(
        raw=raw,
        message=match.group("message").strip(),
        level=normalize_level(match.group("level")),
        timestamp=parse_timestamp(ts_raw) if ts_raw else None,
        line_no=line_no,
    )


def parse_line(line: str, line_no: int = 0) -> LogRecord:
    """Parse a single raw line into a :class:`LogRecord`."""
    raw = line.rstrip("\n").rstrip("\r")
    stripped = raw.strip()
    if detect_format(stripped) == "json":
        try:
            return _parse_json_line(stripped, raw, line_no)
        except ValueError:
            pass
    return _parse_text_line(raw, line_no)


def parse_stream(lines: Iterable[str]) -> Iterator[LogRecord]:
    """Lazily parse an iterable of raw lines, skipping blank ones."""
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        yield parse_line(line, line_no)
