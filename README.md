# valioop-logslice

A Phase 2 CLI tool in the ValiOOP ecosystem that filters and exports structured
(JSON Lines) or unstructured (plain-text) log files.

## Features

- Read from a file path or stdin (`-`)
- Auto-detect log format per line: JSON Lines or plain text
- Filter by **level** (`error`/`warn`/`info`/`debug`), **time range**
  (ISO 8601 or relative like `-1h`, `-30m`), **include regex** (keep matches),
  and **exclude regex** (drop matches)
- Streaming: the input is processed one line at a time and is never loaded
  fully into memory
- Export to **text** (default), **CSV**, or an **HTML report** with
  colour-coded levels
- Returns a `valioop.core.contracts.DataResult` with `format="log"`

## Install

```sh
pip install -e .
```

## CLI

```sh
# Errors from the last hour, written as CSV
logslice run --input app.jsonl --level error --time-from -1h --output errors.csv

# Stream from stdin, keep only lines mentioning TIMEOUT
cat app.log | logslice run --include-regex 'TIMEOUT'

# HTML report of warnings and errors
logslice run --input app.log --level warn --level error \
    --export-format html --output report.html
```

With no `--output`, the rendered export is streamed to stdout.

## Library

```python
from valioop.logslice import slice_logs

result = slice_logs({"input": "app.jsonl", "levels": ["error"], "time_from": "-1h"})
print(result.row_count, result.format)  # -> N log
```

## Configuration

Defaults may be set in the nearest `valioop.toml` under `[logslice]`
(e.g. `export_format`); CLI flags always win.

## Adapter

Registered for valioop-core discovery via the `valioop.tools` entry point as
`logslice = "valioop.logslice.adapter:get_adapter"`.
