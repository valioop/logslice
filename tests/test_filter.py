"""Tests for the logslice filter chain, parsing, streaming, and export."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from valioop.logslice.exporter import to_csv, to_html, to_text
from valioop.logslice.filter import FilterChain, LogSlicer, slice_logs
from valioop.logslice.parser import parse_line, parse_stream
from valioop.logslice.timeparse import parse_boundary, parse_timestamp

FIXTURES = Path(__file__).parent / "fixtures"
JSONL = FIXTURES / "app.jsonl"
PLAIN = FIXTURES / "app.log"

# A fixed "now" so relative time ranges are deterministic. The fixtures span
# 10:00–10:15 on 2026-06-03; pin now just after the last entry.
NOW = datetime(2026, 6, 3, 10, 16, 0, tzinfo=UTC)


# -- parsing / format detection ------------------------------------------


def test_parse_json_line():
    rec = parse_line('{"timestamp": "2026-06-03T10:02:30Z", "level": "ERROR", "message": "boom"}')
    assert rec.level == "error"
    assert rec.message == "boom"
    assert rec.timestamp == datetime(2026, 6, 3, 10, 2, 30, tzinfo=UTC)


def test_parse_plain_line():
    rec = parse_line("2026-06-03 10:02:30 ERROR database TIMEOUT after 5000ms")
    assert rec.level == "error"
    assert rec.timestamp == datetime(2026, 6, 3, 10, 2, 30, tzinfo=UTC)
    assert "TIMEOUT" in rec.message


def test_mixed_format_stream():
    lines = [
        '{"level": "info", "message": "json line"}',
        "2026-06-03 10:00:00 WARN text line",
        "",  # blank lines are skipped
    ]
    records = list(parse_stream(lines))
    assert len(records) == 2
    assert records[0].level == "info"
    assert records[1].level == "warn"


# -- level filter --------------------------------------------------------


@pytest.mark.parametrize("source", [JSONL, PLAIN])
def test_level_filter(source):
    result = slice_logs({"input": str(source), "levels": ["error"]}, now=NOW)
    assert result.row_count == 3
    assert all(r["level"] == "error" for r in result.records)


def test_level_filter_drops_levelless_records():
    # The plain fixture's last line has no level; an active filter excludes it.
    result = slice_logs({"input": str(PLAIN), "levels": ["info", "warn"]}, now=NOW)
    assert result.row_count == 4  # 2 info + 2 warn; the levelless line is dropped
    assert {r["level"] for r in result.records} == {"info", "warn"}


def test_unknown_level_raises():
    with pytest.raises(ValueError):
        slice_logs({"input": str(JSONL), "levels": ["bogus"]}, now=NOW)


# -- time range filter ---------------------------------------------------


def test_time_range_absolute():
    result = slice_logs(
        {
            "input": str(JSONL),
            "time_from": "2026-06-03T10:02:00Z",
            "time_to": "2026-06-03T10:05:00Z",
        },
        now=NOW,
    )
    # 10:02:30, 10:02:31, 10:05:00 inclusive.
    assert result.row_count == 3


def test_time_range_relative():
    # Last 10 minutes from 10:16 -> from 10:06 onward: 10:10 and 10:15.
    result = slice_logs({"input": str(JSONL), "time_from": "-10m"}, now=NOW)
    assert result.row_count == 2


def test_parse_boundary_relative():
    got = parse_boundary("-1h", now=NOW)
    assert got == datetime(2026, 6, 3, 9, 16, 0, tzinfo=UTC)


def test_parse_timestamp_epoch():
    assert parse_timestamp(0) == datetime(1970, 1, 1, tzinfo=UTC)


# -- regex include / exclude ---------------------------------------------


def test_include_regex():
    result = slice_logs({"input": str(JSONL), "include_regex": "TIMEOUT"}, now=NOW)
    assert result.row_count == 2
    assert all("TIMEOUT" in r["message"] for r in result.records)


def test_exclude_regex():
    total = slice_logs({"input": str(JSONL)}, now=NOW).row_count
    result = slice_logs({"input": str(JSONL), "exclude_regex": "TIMEOUT"}, now=NOW)
    assert result.row_count == total - 2
    assert all("TIMEOUT" not in r["message"] for r in result.records)


def test_combined_filters():
    result = slice_logs(
        {"input": str(JSONL), "levels": ["error"], "exclude_regex": "redis"},
        now=NOW,
    )
    # Three errors, one mentions redis -> two remain.
    assert result.row_count == 2


def test_invalid_regex_raises():
    with pytest.raises(ValueError):
        slice_logs({"input": str(JSONL), "include_regex": "("}, now=NOW)


# -- streaming with a 100k-line fixture ----------------------------------


def test_streaming_large_file(tmp_path):
    big = tmp_path / "big.jsonl"
    with big.open("w", encoding="utf-8") as fh:
        for i in range(100_000):
            level = "error" if i % 1000 == 0 else "info"
            fh.write(
                f'{{"timestamp": "2026-06-03T10:00:00Z", "level": "{level}", '
                f'"message": "event {i}"}}\n'
            )

    # iter_matches must stay lazy: pull only the first match without exhausting.
    slicer = LogSlicer({"input": str(big), "levels": ["error"]}, now=NOW)
    first = next(slicer.iter_matches())
    assert first.level == "error"

    result = slice_logs({"input": str(big), "levels": ["error"]}, now=NOW)
    assert result.row_count == 100  # every 1000th of 100k
    assert result.format == "log"


# -- export --------------------------------------------------------------


def test_export_text_csv_html(tmp_path):
    rows = [
        {"timestamp": "2026-06-03T10:02:30+00:00", "level": "error", "message": "boom"},
        {"timestamp": "2026-06-03T10:05:00+00:00", "level": "info", "message": "ok"},
    ]
    assert "boom" in to_text(rows)

    csv_text = to_csv(rows)
    assert csv_text.splitlines()[0] == "timestamp,level,message"
    assert "boom" in csv_text

    html = to_html(rows)
    assert "<table" in html
    assert "#c0392b" in html  # error colour present


def test_export_writes_file(tmp_path):
    out = tmp_path / "errors.csv"
    result = slice_logs(
        {
            "input": str(JSONL),
            "levels": ["error"],
            "export_format": "csv",
            "output": str(out),
        },
        now=NOW,
    )
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "timestamp,level,message"
    assert text.count("\n") == result.row_count + 1  # header + rows


def test_unsupported_format_raises():
    with pytest.raises(ValueError):
        slice_logs({"input": str(JSONL), "export_format": "xml"}, now=NOW)


# -- DataResult contract -------------------------------------------------


def test_data_result_contract():
    result = slice_logs({"input": str(JSONL)}, now=NOW)
    assert result.format == "log"
    assert result.source == str(JSONL)
    assert result.row_count == len(result.records)
    assert set(result.schema) == {"timestamp", "level", "message"}


def test_filter_chain_from_config_empty_keeps_all():
    chain = FilterChain.from_config({})
    assert chain.predicates == []
