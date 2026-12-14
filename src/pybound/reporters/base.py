"""Protocol contracts for report and graph formatters.

Reporter modules must stay independent of one another: they only depend on
``pybound.models``, ``pybound.errors`` and the stdlib. These protocols let the
CLI and engine treat every formatter uniformly.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pybound.models.graph import CyclePath, DependencyGraph, GraphSummary
from pybound.models.report import AnalysisReport


@runtime_checkable
class ReportFormatter(Protocol):
    """Formats a complete :class:`AnalysisReport` into a single string."""

    def format_report(self, report: AnalysisReport) -> str: ...


@runtime_checkable
class GraphFormatter(Protocol):
    """Renders a dependency graph (optionally with detected cycles)."""

    def format_graph(
        self,
        graph: DependencyGraph,
        cycles: tuple[CyclePath, ...] = (),
    ) -> str: ...


__all__ = ["GraphFormatter", "ReportFormatter"]
