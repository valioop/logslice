"""The filter chain and the high-level :class:`LogSlicer` orchestrator.

A :class:`FilterChain` is a list of predicates over :class:`LogRecord`; a record
is kept only if every predicate passes. Each predicate is a small lazy callable
so the whole pipeline stays streaming — records flow one at a time from the
parser, through the filters, and out to the exporter, and the full file is never
held in memory.

:class:`LogSlicer` wires a config mapping into an input source, the parser, the
filter chain, and an optional exporter, and produces a
:class:`valioop.core.contracts.DataResult`.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from valioop.core.contracts import DataResult

from valioop.logslice.exporter import EXPORT_FORMATS, export, record_to_row
from valioop.logslice.parser import LogRecord, normalize_level, parse_stream
from valioop.logslice.timeparse import parse_boundary

__all__ = [
    "FilterChain",
    "LogSlicer",
    "Predicate",
    "level_filter",
    "regex_filter",
    "slice_logs",
    "time_range_filter",
]

Predicate = Callable[[LogRecord], bool]

# Levels ordered from least to most severe; a ``--level error`` filter keeps
# records at that level only (exact match), matching the spec's enumerated set.
VALID_LEVELS: tuple[str, ...] = ("debug", "info", "warn", "error")


def level_filter(levels: Iterable[str]) -> Predicate:
    """Keep records whose normalized level is in ``levels``.

    Records with no detectable level are dropped when a level filter is active,
    since they cannot be confirmed to match.
    """
    wanted = {normalize_level(lvl) for lvl in levels}
    wanted.discard(None)

    def predicate(record: LogRecord) -> bool:
        return record.level in wanted

    return predicate


def time_range_filter(
    start: datetime | None, end: datetime | None
) -> Predicate:
    """Keep records whose timestamp falls in ``[start, end]`` (inclusive).

    Records without a parseable timestamp are dropped when a bound is set —
    they cannot be placed in the window.
    """

    def predicate(record: LogRecord) -> bool:
        ts = record.timestamp
        if ts is None:
            return False
        if start is not None and ts < start:
            return False
        if end is not None and ts > end:
            return False
        return True

    return predicate


def regex_filter(pattern: re.Pattern[str], *, keep: bool) -> Predicate:
    """Match ``pattern`` against the record's raw line.

    When ``keep`` is True the record survives only if it matches (include);
    when False it survives only if it does *not* match (exclude).
    """

    def predicate(record: LogRecord) -> bool:
        found = pattern.search(record.raw) is not None
        return found if keep else not found

    return predicate


@dataclass
class FilterChain:
    """An AND-combination of predicates applied lazily to a record stream."""

    predicates: list[Predicate]

    def matches(self, record: LogRecord) -> bool:
        """True when every predicate accepts ``record``."""
        return all(predicate(record) for predicate in self.predicates)

    def apply(self, records: Iterable[LogRecord]) -> Iterator[LogRecord]:
        """Yield only the records that pass the whole chain."""
        for record in records:
            if self.matches(record):
                yield record

    @classmethod
    def from_config(
        cls, config: dict[str, Any], *, now: datetime | None = None
    ) -> FilterChain:
        """Build a chain from a config mapping.

        Recognized keys: ``level``/``levels``, ``time_from``, ``time_to``,
        ``include_regex``, ``exclude_regex``. Unknown keys are ignored.
        """
        predicates: list[Predicate] = []

        raw_levels = config.get("levels", config.get("level"))
        if raw_levels:
            levels = [raw_levels] if isinstance(raw_levels, str) else list(raw_levels)
            for lvl in levels:
                if normalize_level(lvl) is None:
                    raise ValueError(
                        f"Unknown level {lvl!r}. Expected one of {', '.join(VALID_LEVELS)}."
                    )
            predicates.append(level_filter(levels))

        start = parse_boundary(config.get("time_from"), now=now)
        end = parse_boundary(config.get("time_to"), now=now)
        if config.get("time_from") and start is None:
            raise ValueError(f"Could not parse time_from: {config['time_from']!r}")
        if config.get("time_to") and end is None:
            raise ValueError(f"Could not parse time_to: {config['time_to']!r}")
        if start is not None or end is not None:
            predicates.append(time_range_filter(start, end))

        include = config.get("include_regex")
        if include:
            predicates.append(regex_filter(_compile(include), keep=True))

        exclude = config.get("exclude_regex")
        if exclude:
            predicates.append(regex_filter(_compile(exclude), keep=False))

        return cls(predicates)


def _compile(pattern: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"Invalid regular expression {pattern!r}: {exc}") from exc


@contextmanager
def _open_source(source: str | Path) -> Iterator[Iterable[str]]:
    """Open ``source`` as a line iterable. ``"-"`` means stdin."""
    if source == "-" or source is None:
        yield sys.stdin
        return
    handle = Path(source).open("r", encoding="utf-8", errors="replace")
    try:
        yield handle
    finally:
        handle.close()


class LogSlicer:
    """Stream a log source through the filter chain and optionally export it."""

    def __init__(self, config: dict[str, Any], *, now: datetime | None = None):
        self.config = config
        self._now = now
        self.source = config.get("input", config.get("source", "-"))
        self.export_format = (config.get("export_format") or "text").lower()
        if self.export_format not in EXPORT_FORMATS:
            raise ValueError(
                f"Unsupported export format: {self.export_format!r}. "
                f"Expected one of {', '.join(EXPORT_FORMATS)}."
            )
        self.output = config.get("output")
        self.chain = FilterChain.from_config(config, now=now)

    def iter_matches(self) -> Iterator[LogRecord]:
        """Yield matching records lazily from the configured source."""
        with _open_source(self.source) as lines:
            yield from self.chain.apply(parse_stream(lines))

    def run(self) -> DataResult:
        """Execute the slice, write any export, and return a DataResult.

        The matched records are collected into the result's ``records`` tuple so
        downstream tools can consume them; the *input* is still streamed, so a
        100k-line file is processed a line at a time even though the (far
        smaller) matched set is materialized for the contract.
        """
        warnings: list[str] = []
        rows: list[dict[str, Any]] = []
        for record in self.iter_matches():
            rows.append(record_to_row(record))

        if self.output:
            export(rows, self.export_format, self.output)

        schema = {"timestamp": "datetime", "level": "string", "message": "string"}
        return DataResult(
            records=tuple(rows),
            schema=schema,
            source=None if self.source == "-" else str(self.source),
            row_count=len(rows),
            format="log",
            warnings=tuple(warnings),
        )


def slice_logs(config: dict[str, Any], *, now: datetime | None = None) -> DataResult:
    """Convenience wrapper: build a :class:`LogSlicer` and run it."""
    return LogSlicer(config, now=now).run()
