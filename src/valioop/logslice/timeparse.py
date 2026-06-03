"""Timestamp and time-range parsing helpers.

Two flavours of time input are supported:

* **Absolute** — ISO 8601 strings (``2026-06-03T12:30:00Z``,
  ``2026-06-03 12:30:00``) and epoch seconds (int/float).
* **Relative** — an offset from *now* written as ``-1h``, ``-30m``, ``-2d``,
  ``-45s``, used by the ``--time-from`` / ``--time-to`` CLI options to express
  "the last hour" without spelling out a wall-clock time.

All returned datetimes are timezone-aware and normalized to UTC so that
comparisons against parsed log timestamps never mix naive and aware values.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

__all__ = ["parse_boundary", "parse_timestamp"]

_RELATIVE_RE = re.compile(r"^\s*([+-]?\d+)\s*([smhdw])\s*$", re.IGNORECASE)
_UNIT_SECONDS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
}


def _ensure_utc(dt: datetime) -> datetime:
    """Attach UTC to a naive datetime, otherwise convert to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_timestamp(value: Any) -> datetime | None:
    """Parse an absolute timestamp into a UTC-aware datetime, or ``None``.

    Accepts ISO 8601 strings (with a trailing ``Z`` or an offset), a space
    instead of ``T``, and numeric epoch seconds. Returns ``None`` when the value
    cannot be interpreted, so callers can treat unparseable timestamps as
    "no timestamp" rather than crashing mid-stream.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return _ensure_utc(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(float(value), tz=UTC)

    text = str(value).strip()
    if not text:
        return None

    # Numeric string -> epoch seconds.
    try:
        return datetime.fromtimestamp(float(text), tz=UTC)
    except ValueError:
        pass

    candidate = text.replace("Z", "+00:00").replace("z", "+00:00")
    try:
        return _ensure_utc(datetime.fromisoformat(candidate))
    except ValueError:
        return None


def parse_boundary(value: Any, *, now: datetime | None = None) -> datetime | None:
    """Parse a time-range boundary, accepting relative offsets like ``-1h``.

    ``now`` defaults to the current UTC time and exists mainly so tests can pin
    the reference point. Absolute timestamps fall through to
    :func:`parse_timestamp`.
    """
    if value is None:
        return None
    reference = now or datetime.now(UTC)

    if isinstance(value, str):
        match = _RELATIVE_RE.match(value)
        if match:
            amount = int(match.group(1))
            unit = match.group(2).lower()
            return reference + timedelta(seconds=amount * _UNIT_SECONDS[unit])

    return parse_timestamp(value)
