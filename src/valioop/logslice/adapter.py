"""ToolAdapter implementation that plugs logslice into valioop-core.

Discovered through the ``valioop.tools`` entry-point group and invoked with a
plain ``config`` mapping (the same keys :class:`~valioop.logslice.filter.LogSlicer`
accepts). It performs one slice and returns a
:class:`~valioop.core.contracts.ToolResult` whose payload is the matched
:class:`~valioop.core.contracts.DataResult`.
"""

from __future__ import annotations

from typing import Any

from valioop.core.contracts import (
    Finding,
    Phase,
    Severity,
    Status,
    ToolResult,
)

from valioop.logslice import __version__
from valioop.logslice.filter import LogSlicer


class LogsliceAdapter:
    """Adapter exposing logslice's filtering as a ValiOOP Phase TWO tool."""

    name = "logslice"

    def run(self, config: dict[str, Any]) -> ToolResult:
        """Slice the log source described by ``config``."""
        try:
            result = LogSlicer(config).run()
        except Exception as exc:  # surfaced as a clean ERROR ToolResult
            return ToolResult(
                tool=self.name,
                phase=Phase.TWO,
                status=Status.ERROR,
                version=__version__,
                error_message=f"{type(exc).__name__}: {exc}",
                findings=(
                    Finding(severity=Severity.ERROR, message=str(exc), source=self.name),
                ),
            )

        findings = tuple(
            Finding(severity=Severity.WARN, message=w, source=self.name)
            for w in result.warnings
        )
        status = Status.WARN if findings else Status.OK
        metadata: dict[str, Any] = {
            "row_count": result.row_count,
            "export_format": config.get("export_format", "text"),
            "source": result.source,
        }
        return ToolResult(
            tool=self.name,
            phase=Phase.TWO,
            status=status,
            version=__version__,
            payload=result,
            findings=findings,
            metadata=metadata,
        )


def get_adapter() -> LogsliceAdapter:
    """Entry-point factory returning a ready adapter instance."""
    return LogsliceAdapter()
