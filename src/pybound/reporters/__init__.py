"""Output formatters: report renderers, graph renderers, and metrics renderers.

Only ``pybound.errors`` and ``pybound.models`` (plus the stdlib) are imported
here or by the individual formatter modules. Formatters must never depend on
``config``, ``scanner``, ``graph``, ``rules``, ``engine`` or ``cli``.
"""

from __future__ import annotations

from pybound.errors import ErrorCode, OutputError
from pybound.models.graph import CyclePath, DependencyGraph, GraphSummary, ModuleMetrics
from pybound.models.report import AnalysisReport, Severity
from pybound.reporters.ascii_tree import AsciiGraphFormatter
from pybound.reporters.base import GraphFormatter, ReportFormatter
from pybound.reporters.dot import DotFormatter
from pybound.reporters.json_rep import JsonReporter, format_metrics_json
from pybound.reporters.mermaid import MermaidFormatter
from pybound.reporters.sarif import SarifReporter
from pybound.reporters.text import TextReporter, format_metrics_table

REPORT_FORMATS = ("text", "json", "sarif")
GRAPH_FORMATS = ("mermaid", "dot", "ascii")
METRICS_FORMATS = ("text", "json")

_REPORT_FORMATTERS = {
    "text": lambda **kwargs: TextReporter(**kwargs),
    "json": lambda **_kwargs: JsonReporter(indent=2),
    "sarif": lambda **_kwargs: SarifReporter(),
}

_GRAPH_FORMATTERS = {
    "mermaid": lambda **_kwargs: MermaidFormatter(),
    "dot": lambda **_kwargs: DotFormatter(),
    "ascii": lambda **_kwargs: AsciiGraphFormatter(),
}

_METRICS_TEXT = "text"
_METRICS_JSON = "json"


def _unknown_format(fmt: str, supported: tuple[str, ...]) -> OutputError:
    return OutputError(
        f"unknown output format: {fmt!r}",
        code=ErrorCode.UNKNOWN_FORMAT,
        context={"format": fmt, "supported": list(supported)},
        hint=f"supported formats: {', '.join(supported)}",
    )


def render_report(
    report: AnalysisReport,
    fmt: str,
    *,
    use_color: bool = False,
    show_trace: bool = False,
    fail_on: Severity = Severity.ERROR,
) -> str:
    """Render ``report`` using a named report format."""
    factory = _REPORT_FORMATTERS.get(fmt)
    if factory is None:
        raise _unknown_format(fmt, REPORT_FORMATS)
    return factory(use_color=use_color, show_trace=show_trace, fail_on=fail_on).format_report(report)


def render_graph(
    graph: DependencyGraph,
    fmt: str,
    *,
    cycles: tuple[CyclePath, ...] = (),
) -> str:
    """Render ``graph`` using a named graph format."""
    formatter = _GRAPH_FORMATTERS.get(fmt)
    if formatter is None:
        raise _unknown_format(fmt, GRAPH_FORMATS)
    return formatter().format_graph(graph, cycles)


def render_metrics(
    metrics: tuple[ModuleMetrics, ...],
    summary: GraphSummary,
    fmt: str,
    *,
    use_color: bool = False,
) -> str:
    """Render coupling metrics using a named metrics format."""
    if fmt == _METRICS_TEXT:
        return format_metrics_table(metrics, summary, use_color=use_color)
    if fmt == _METRICS_JSON:
        return format_metrics_json(metrics, summary)
    raise _unknown_format(fmt, METRICS_FORMATS)


__all__ = [
    "GRAPH_FORMATS",
    "GraphFormatter",
    "METRICS_FORMATS",
    "REPORT_FORMATS",
    "ReportFormatter",
    "AsciiGraphFormatter",
    "DotFormatter",
    "JsonReporter",
    "MermaidFormatter",
    "SarifReporter",
    "TextReporter",
    "format_metrics_json",
    "format_metrics_table",
    "render_graph",
    "render_metrics",
    "render_report",
]
