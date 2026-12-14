"""JSON report and metrics formatter."""

from __future__ import annotations

import json

from pybound.models.graph import GraphSummary, ModuleMetrics
from pybound.models.report import AnalysisReport


class JsonReporter:
    """Serializes an :class:`AnalysisReport` as pretty JSON."""

    def __init__(self, *, indent: int = 2) -> None:
        self.indent = indent

    def format_report(self, report: AnalysisReport) -> str:
        return json.dumps(
            report.to_dict(),
            indent=self.indent,
            ensure_ascii=False,
        )


def format_metrics_json(
    metrics: tuple[ModuleMetrics, ...],
    summary: GraphSummary,
    *,
    indent: int = 2,
) -> str:
    """Serialize coupling metrics plus the project summary as JSON."""
    payload = {
        "summary": summary.to_dict(),
        "metrics": [item.to_dict() for item in metrics],
    }
    return json.dumps(payload, indent=indent, ensure_ascii=False)
