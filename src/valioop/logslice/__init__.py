"""valioop-logslice — filter and export structured or unstructured logs.

A Phase TWO tool that streams a log file (or stdin) without loading it fully
into memory, auto-detects whether each line is JSON Lines or plain text, filters
by level, time range, and include/exclude regular expressions, and exports the
matched entries as text, CSV, or an HTML report. The run is reported back to the
rest of the ecosystem as a :class:`valioop.core.contracts.DataResult` whose
``format`` is ``"log"``.
"""

from __future__ import annotations

__version__ = "1.0.0"

from valioop.logslice.filter import LogSlicer, slice_logs

__all__ = ["LogSlicer", "__version__", "slice_logs"]
