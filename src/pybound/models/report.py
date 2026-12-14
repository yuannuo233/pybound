"""Analysis output models shared across rules, engine, reporters, and CLI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from pybound.models.graph import CyclePath, DependencyGraph, GraphSummary, ModuleMetrics
from pybound.models.ir import ParseWarning
from pybound.trace import StageTrace


class Severity(str, Enum):
    """Violation severity level."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Violation:
    """Single rule violation with exact location and actionable explanation."""

    rule_id: str
    rule_name: str
    severity: Severity
    message: str
    source_module: str
    target_module: str | None = None
    file_path: Path | None = None
    line: int | None = None
    col: int | None = None
    hint: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "severity": self.severity.value,
            "message": self.message,
            "source_module": self.source_module,
            "target_module": self.target_module,
            "file_path": str(self.file_path) if self.file_path is not None else None,
            "line": self.line,
            "col": self.col,
            "hint": self.hint,
        }


@dataclass(frozen=True)
class AnalysisReport:
    """Complete immutable output of a pybound analysis run."""

    root_path: Path
    config_path: Path | None
    graph: DependencyGraph
    cycles: tuple[CyclePath, ...]
    metrics: tuple[ModuleMetrics, ...]
    summary: GraphSummary
    violations: tuple[Violation, ...]
    warnings: tuple[ParseWarning, ...] = ()
    traces: tuple[StageTrace, ...] = ()
    suppressed_count: int = 0
    tool_version: str = "0.1.0"
    metadata: dict[str, object] = field(default_factory=dict)

    @property
    def error_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == Severity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == Severity.INFO)

    def has_failures(self, *, fail_on: Severity = Severity.ERROR) -> bool:
        if fail_on == Severity.INFO:
            return len(self.violations) > 0
        if fail_on == Severity.WARNING:
            return (self.error_count + self.warning_count) > 0
        return self.error_count > 0

    def to_dict(self) -> dict[str, object]:
        return {
            "tool": "pybound",
            "version": self.tool_version,
            "root_path": str(self.root_path),
            "config_path": str(self.config_path) if self.config_path else None,
            "summary": self.summary.to_dict(),
            "counts": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "infos": self.info_count,
                "suppressed": self.suppressed_count,
                "parse_warnings": len(self.warnings),
            },
            "violations": [v.to_dict() for v in self.violations],
            "cycles": [c.to_dict() for c in self.cycles],
            "metrics": [m.to_dict() for m in self.metrics],
            "warnings": [w.to_dict() for w in self.warnings],
            "traces": [t.to_dict() for t in self.traces],
        }
