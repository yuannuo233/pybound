"""Unit tests for the reporter subsystem and its architecture contract."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from pybound.errors import ErrorCode, OutputError
from pybound.models import (
    AnalysisReport,
    CyclePath,
    DependencyEdge,
    DependencyGraph,
    GraphSummary,
    ModuleInfo,
    ModuleMetrics,
    ParseWarning,
    Severity,
    Violation,
)
from pybound.reporters import (
    GRAPH_FORMATS,
    METRICS_FORMATS,
    REPORT_FORMATS,
    format_metrics_table,
    render_graph,
    render_metrics,
    render_report,
)


def _sample_graph() -> DependencyGraph:
    edges = (
        DependencyEdge("app.api", "app.service.orders"),
        DependencyEdge("app.service.orders", "app.service.billing"),
        DependencyEdge("app.service.billing", "app.service.orders"),
        DependencyEdge("app.api", "requests", is_external=True),
    )
    return DependencyGraph(
        modules={
            "app.api": ModuleInfo("app.api", Path("src/app/api.py"), Path("src"), True),
            "app.service.orders": ModuleInfo(
                "app.service.orders", Path("src/app/service/orders.py"), Path("src"), True
            ),
            "app.service.billing": ModuleInfo(
                "app.service.billing", Path("src/app/service/billing.py"), Path("src"), True
            ),
        },
        edges=edges,
        adjacency={
            "app.api": frozenset({"app.service.orders"}),
            "app.service.orders": frozenset({"app.service.billing"}),
            "app.service.billing": frozenset({"app.service.orders"}),
        },
        reverse_adjacency={
            "app.api": frozenset(),
            "app.service.orders": frozenset({"app.api", "app.service.billing"}),
            "app.service.billing": frozenset({"app.service.orders"}),
        },
        external_nodes=frozenset({"requests"}),
    )


def _sample_report() -> AnalysisReport:
    graph = _sample_graph()
    cycles = (
        CyclePath(
            nodes=("app.service.orders", "app.service.billing", "app.service.orders"),
            scc_members=("app.service.orders", "app.service.billing"),
            evidence_edges=(graph.edges[1], graph.edges[2]),
        ),
    )
    metrics = (
        ModuleMetrics("app.service.orders", 2, 1, 0, 0.33, False),
        ModuleMetrics("app.api", 0, 1, 1, 1.0, False),
    )
    summary = GraphSummary(
        module_count=3,
        internal_edge_count=3,
        external_dependency_count=1,
        cycle_count=1,
        orphan_count=0,
        average_instability=0.5,
        max_fan_in=("app.service.orders", 2),
        max_fan_out=("app.api", 1),
    )
    return AnalysisReport(
        root_path=Path("."),
        config_path=None,
        graph=graph,
        cycles=cycles,
        metrics=metrics,
        summary=summary,
        violations=(
            Violation(
                rule_id="R001",
                rule_name="layer-violation",
                severity=Severity.ERROR,
                message="api may not import service in strict mode",
                source_module="app.api",
                target_module="app.service.orders",
                file_path=Path("src/app/api.py"),
                line=3,
                col=1,
                hint="move the import into the service layer",
            ),
            Violation(
                rule_id="R005",
                rule_name="undeclared-dependency",
                severity=Severity.WARNING,
                message="requests is not declared in pyproject.toml",
                source_module="app.api",
                target_module="requests",
                file_path=Path("src/app/api.py"),
                line=4,
            ),
        ),
        warnings=(ParseWarning(Path("src/app/api.py"), "cannot resolve imports", 1),),
        suppressed_count=1,
        tool_version="0.1.0",
    )


class ReporterTests(unittest.TestCase):
    def test_report_formats_and_no_ansi_when_color_disabled(self) -> None:
        report = _sample_report()
        for fmt in REPORT_FORMATS:
            rendered = render_report(report, fmt, use_color=False)
            self.assertTrue(rendered.strip())
            self.assertNotIn("\x1b[", rendered)

    def test_unknown_report_format_raises_e601(self) -> None:
        with self.assertRaises(OutputError) as ctx:
            render_report(_sample_report(), "xml")
        self.assertEqual(ctx.exception.code, ErrorCode.UNKNOWN_FORMAT)
        self.assertEqual(ctx.exception.context["format"], "xml")
        self.assertIn("text", ctx.exception.context["supported"])

    def test_json_report_is_valid(self) -> None:
        payload = json.loads(render_report(_sample_report(), "json"))
        self.assertEqual(payload["version"], "0.1.0")
        self.assertEqual(payload["counts"]["suppressed"], 1)

    def test_sarif_shape_and_hint_in_result_properties(self) -> None:
        payload = json.loads(render_report(_sample_report(), "sarif"))
        self.assertEqual(payload["version"], "2.1.0")
        run = payload["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "pybound")
        rules = {rule["id"]: rule["name"] for rule in run["tool"]["driver"]["rules"]}
        self.assertTrue({"R001", "R002", "R003", "R004", "R005"} <= set(rules))
        for name in rules.values():
            self.assertTrue(name.isidentifier(), msg=f"SARIF rule name not identifier: {name}")

        result = run["results"][0]
        self.assertEqual(result["ruleId"], "R001")
        self.assertEqual(result["level"], "error")
        self.assertNotIn("properties", result["message"])
        self.assertEqual(result["properties"]["hint"], "move the import into the service layer")
        location = result["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], "src/app/api.py")
        self.assertEqual(location["region"]["startLine"], 3)
        self.assertEqual(location["region"]["startColumn"], 2)

    def test_graph_formats_and_ascii_annotations(self) -> None:
        graph = _sample_graph()
        cycles = (
            CyclePath(
                nodes=("app.service.orders", "app.service.billing", "app.service.orders"),
                scc_members=("app.service.orders", "app.service.billing"),
                evidence_edges=(graph.edges[1], graph.edges[2]),
            ),
        )
        for fmt in GRAPH_FORMATS:
            rendered = render_graph(graph, fmt, cycles=cycles)
            self.assertTrue(rendered.strip())

        ascii_out = render_graph(graph, "ascii", cycles=cycles)
        self.assertIn("[CYCLE]", ascii_out)
        self.assertIn("[ext]", ascii_out)

    def test_metrics_preserves_caller_order_and_handles_empty_max_fan(self) -> None:
        report = _sample_report()
        for fmt in METRICS_FORMATS:
            rendered = render_metrics(report.metrics, report.summary, fmt)
            self.assertTrue(rendered.strip())

        # Input order has app.service.orders before app.api; formatters must not re-sort.
        payload = json.loads(render_metrics(report.metrics, report.summary, "json"))
        self.assertEqual(payload["metrics"][0]["module"], "app.service.orders")
        self.assertEqual(payload["metrics"][1]["module"], "app.api")

        empty_summary = GraphSummary(0, 0, 0, 0, 0, 0.0, max_fan_in=None, max_fan_out=None)
        empty_table = format_metrics_table((), empty_summary)
        self.assertIsInstance(empty_table, str)
        self.assertIn("Project: 0 modules", empty_table)

    def test_reporters_only_import_models_errors_and_stdlib(self) -> None:
        root = Path(__file__).resolve().parents[2] / "src" / "pybound" / "reporters"
        allowed_stdlib = {"__future__", "json", "pathlib", "typing", "urllib"}
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        continue
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    top = module.split(".")[0]
                    if top == "pybound":
                        parts = module.split(".")[1:]
                        self.assertIn(parts[0], {"errors", "models", "reporters"}, msg=f"{path.name} imports {module}")
                    else:
                        self.assertIn(top, allowed_stdlib, msg=f"{path.name} imports {module}")
