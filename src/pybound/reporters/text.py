"""Human-readable terminal report formatter."""

from __future__ import annotations

from pybound.models.graph import GraphSummary, ModuleMetrics
from pybound.models.report import AnalysisReport, Severity, Violation

_RESET = "\x1b[0m"
_BOLD = "\x1b[1m"
_DIM = "\x1b[2m"
_RED = "\x1b[31m"
_GREEN = "\x1b[32m"
_YELLOW = "\x1b[33m"
_CYAN = "\x1b[36m"

_SEVERITY_COLORS = {
    Severity.ERROR: _RED,
    Severity.WARNING: _YELLOW,
    Severity.INFO: _CYAN,
}


def _paint(text: str, color: str, *, enabled: bool) -> str:
    """Wrap ``text`` in an ANSI color, but only when colors are enabled."""
    if not enabled:
        return text
    return f"{color}{text}{_RESET}"


def _row(label: str, value: object) -> str:
    return f"  {label + ':':<17}{value}"


class TextReporter:
    """Renders analysis results as a scannable terminal report.

    Without ``use_color`` the output contains no ANSI escape sequences at
    all, so it stays readable in CI logs and redirected files.
    """

    def __init__(
        self,
        *,
        use_color: bool = False,
        show_trace: bool = False,
        fail_on: Severity = Severity.ERROR,
    ) -> None:
        self.use_color = use_color
        self.show_trace = show_trace
        self.fail_on = fail_on

    def format_report(self, report: AnalysisReport) -> str:
        color = self.use_color
        lines: list[str] = []

        lines.append(_paint(f"pybound v{report.tool_version}", _BOLD, enabled=color))
        config_note = (
            f"config: {report.config_path}" if report.config_path else "config: built-in defaults"
        )
        lines.append(f"root: {report.root_path}  ({config_note})")
        lines.append("")

        lines.append(_paint("Summary", _BOLD, enabled=color))
        lines.append(_row("modules", report.summary.module_count))
        lines.append(_row("internal edges", report.summary.internal_edge_count))
        lines.append(_row("external deps", report.summary.external_dependency_count))
        lines.append(_row("cycles", report.summary.cycle_count))
        lines.append(
            _row(
                "violations",
                f"{report.error_count} error, {report.warning_count} warning, {report.info_count} info",
            )
        )
        if report.suppressed_count:
            lines.append(_row("suppressed", report.suppressed_count))
        lines.append(_row("failing on", self.fail_on.value))
        lines.append("")

        if report.violations:
            lines.append(_paint("Violations", _BOLD, enabled=color))
            for violation in report.violations:
                lines.extend(self._format_violation(violation, color))
        else:
            lines.append(_paint("No violations found.", _GREEN, enabled=color))
            lines.append("")

        if report.cycles:
            lines.append(_paint("Cycles", _BOLD, enabled=color))
            for cycle in report.cycles:
                lines.append(f"  {cycle.display_path}")
            lines.append("")

        if report.warnings:
            lines.append(_paint("Parse warnings", _BOLD, enabled=color))
            for warning in report.warnings:
                location = str(warning.file_path)
                if warning.line is not None:
                    location = f"{location}:{warning.line}"
                lines.append(f"  [{warning.code}] {location} {warning.message}")
            lines.append("")

        if self.show_trace and report.traces:
            lines.append(_paint("Trace", _DIM, enabled=color))
            for trace in report.traces:
                detail = ""
                if trace.details:
                    pairs = ", ".join(f"{k}={v}" for k, v in trace.details.items())
                    detail = f" | {pairs}"
                lines.append(f"  [trace] {trace.stage:<12} {trace.duration_ms:7.2f} ms{detail}")
            lines.append("")

        passed = not report.has_failures(fail_on=self.fail_on)
        verdict = "PASS" if passed else "FAIL"
        lines.append(_paint(f"== {verdict} ==", _GREEN if passed else _RED, enabled=color))
        return "\n".join(lines)

    def _format_violation(self, violation: Violation, color: bool) -> list[str]:
        label = violation.severity.value.upper()
        severity = _paint(label, _SEVERITY_COLORS.get(violation.severity, _BOLD), enabled=color)
        location = "<no location>"
        if violation.file_path is not None:
            location = str(violation.file_path)
            if violation.line is not None:
                location = f"{location}:{violation.line}"
                if violation.col is not None:
                    location = f"{location}:{violation.col}"
        target = violation.target_module or "-"
        head = (
            f"  [{violation.rule_id}] {severity}  {location}  "
            f"{violation.source_module} -> {target}  {violation.rule_name}"
        )
        lines = [_paint(head, _BOLD, enabled=color)]
        lines.append(f"      {violation.message}")
        if violation.hint:
            lines.append(f"      hint: {violation.hint}")
        lines.append("")
        return lines


def _status(metrics: ModuleMetrics) -> str:
    if metrics.is_orphan:
        return "orphan"
    if metrics.efferent_coupling >= 5 or metrics.afferent_coupling >= 5:
        return "hub"
    return "ok"


def format_metrics_table(
    metrics: tuple[ModuleMetrics, ...],
    summary: GraphSummary,
    *,
    use_color: bool = False,
) -> str:
    """Aligned monospace coupling-metrics table with a project footer.

    Rows are rendered in the order given; sorting is the caller's choice.
    """
    headers = ("Module", "Ca", "Ce", "Ext", "Instability", "Status")
    rows: list[tuple[str, ...]] = [headers]
    for item in metrics:
        rows.append(
            (
                item.module,
                str(item.afferent_coupling),
                str(item.efferent_coupling),
                str(item.external_dependencies),
                f"{item.instability:.2f}",
                _status(item),
            )
        )

    widths = [max(len(row[index]) for row in rows) for index in range(len(headers))]
    table: list[str] = []
    for index, row in enumerate(rows):
        padded = "  ".join(cell.ljust(widths[column]) for column, cell in enumerate(row)).rstrip()
        if index == 0:
            table.append(_paint(padded, _BOLD, enabled=use_color))
        elif row[5] == "orphan" and use_color:
            table.append(_paint(padded, _DIM, enabled=True))
        elif row[5] == "hub" and use_color:
            table.append(_paint(padded, _YELLOW, enabled=True))
        else:
            table.append(padded)

    lines = ["Module Coupling Metrics", ""]
    lines.extend(table)
    lines.append("")
    lines.append(
        f"Project: {summary.module_count} modules, "
        f"{summary.internal_edge_count} internal edges, "
        f"{summary.external_dependency_count} external deps, "
        f"{summary.cycle_count} cycles, "
        f"{summary.orphan_count} orphans, "
        f"avg instability {summary.average_instability:.2f}"
    )
    if summary.max_fan_in:
        lines.append(f"max fan-in:  {summary.max_fan_in[0]} ({summary.max_fan_in[1]})")
    if summary.max_fan_out:
        lines.append(f"max fan-out: {summary.max_fan_out[0]} ({summary.max_fan_out[1]})")
    return "\n".join(lines)
