"""Click-based command line interface for logslice.

Reads defaults from ``valioop.toml [logslice]`` so a project can standardize the
default level filter or export format, while CLI flags win for one-off runs.

Examples::

    logslice run --input app.jsonl --level error --time-from -1h --output errors.csv
    cat app.log | logslice run --input - --include-regex 'TIMEOUT'
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path
from typing import Any

import click

from valioop.logslice import __version__
from valioop.logslice.exporter import EXPORT_FORMATS
from valioop.logslice.filter import VALID_LEVELS, LogSlicer

CONFIG_FILE = "valioop.toml"


def _load_config(start: Path | None = None) -> dict[str, Any]:
    """Load the ``[logslice]`` table from the nearest ``valioop.toml``."""
    here = (start or Path.cwd()).resolve()
    for directory in (here, *here.parents):
        candidate = directory / CONFIG_FILE
        if candidate.is_file():
            with candidate.open("rb") as handle:
                data = tomllib.load(handle)
            section = data.get("logslice", {})
            return section if isinstance(section, dict) else {}
    return {}


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="logslice")
def main() -> None:
    """Filter and export structured (JSON Lines) or plain-text logs."""


@main.command()
@click.option(
    "--input",
    "input_",
    default="-",
    help="Input log path, or '-' for stdin (default).",
)
@click.option(
    "--level",
    "levels",
    multiple=True,
    type=click.Choice(VALID_LEVELS),
    help="Keep only entries at this level (repeatable).",
)
@click.option("--time-from", "time_from", default=None, help="Lower time bound (ISO 8601 or relative, e.g. -1h).")
@click.option("--time-to", "time_to", default=None, help="Upper time bound (ISO 8601 or relative, e.g. -30m).")
@click.option("--include-regex", "include_regex", default=None, help="Keep lines matching this pattern.")
@click.option("--exclude-regex", "exclude_regex", default=None, help="Drop lines matching this pattern.")
@click.option("-o", "--output", "output", default=None, help="Output path for the export.")
@click.option(
    "--export-format",
    type=click.Choice(EXPORT_FORMATS),
    default=None,
    help="Export format (default: text, or config value).",
)
def run(
    input_: str,
    levels: tuple[str, ...],
    time_from: str | None,
    time_to: str | None,
    include_regex: str | None,
    exclude_regex: str | None,
    output: str | None,
    export_format: str | None,
) -> None:
    """Slice INPUT logs by level/time/regex and export the matches."""
    file_config = _load_config()
    config: dict[str, Any] = dict(file_config)
    config["input"] = input_
    if levels:
        config["levels"] = list(levels)
    if time_from is not None:
        config["time_from"] = time_from
    if time_to is not None:
        config["time_to"] = time_to
    if include_regex is not None:
        config["include_regex"] = include_regex
    if exclude_regex is not None:
        config["exclude_regex"] = exclude_regex
    if output is not None:
        config["output"] = output
    config["export_format"] = export_format or file_config.get("export_format", "text")

    try:
        result = LogSlicer(config).run()
    except (ValueError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc)) from exc

    if output:
        click.echo(f"Matched {result.row_count} entr(ies) -> {config['export_format']}: {output}")
    else:
        # No output path: stream the rendered export to stdout.
        from valioop.logslice.exporter import render

        click.echo(render(list(result.records), config["export_format"]), nl=False)


if __name__ == "__main__":
    sys.exit(main())
