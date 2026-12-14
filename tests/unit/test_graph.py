"""Unit tests for pybound.graph (builder, collapse, focus, cycles, metrics)."""

from __future__ import annotations

from pathlib import Path
import unittest

from pybound.errors import ErrorCode, GraphError
from pybound.graph import (
    build_dependency_graph,
    collapse_graph_by_depth,
    compute_metrics,
    find_cycles,
    focus_subgraph,
)
from pybound.models import ImportKind, ImportRef, ImportScope, ModuleInfo


def _ref(
    src: str,
    tgt: str,
    *,
    kind: ImportKind = ImportKind.INTERNAL,
    scope: ImportScope = ImportScope.TOP_LEVEL,
    line: int = 1,
) -> ImportRef:
    return ImportRef(
        source_module=src,
        target_module=tgt,
        raw_target=tgt,
        imported_name=None,
        file_path=Path(f"src/{src.replace('.', '/')}.py"),
        line=line,
        col=0,
        scope=scope,
        kind=kind,
    )


def _mod(name: str, refs: list[ImportRef]) -> ModuleInfo:
    return ModuleInfo(
        name=name,
        file_path=Path(f"src/{name.replace('.', '/')}.py"),
        source_root=Path("src"),
        is_package=False,
        imports=tuple(refs),
        line_count=10,
    )


class GraphTests(unittest.TestCase):
    def test_collapse_merges_duplicate_edges_and_drops_intra_group(self) -> None:
        modules = [
            _mod("app.api.a", [_ref("app.api.a", "app.svc.x"), _ref("app.api.a", "app.api.b")]),
            _mod("app.api.b", [_ref("app.api.b", "app.svc.y")]),
            _mod("app.svc.x", []),
            _mod("app.svc.y", []),
        ]
        graph = build_dependency_graph(modules)
        collapsed = collapse_graph_by_depth(graph, depth=2)

        self.assertEqual(collapsed.internal_nodes, ("app.api", "app.svc"))
        self.assertEqual(len(collapsed.edges), 1)
        edge = collapsed.edges[0]
        self.assertEqual((edge.source, edge.target), ("app.api", "app.svc"))
        self.assertEqual(len(edge.references), 2)

    def test_collapse_rejects_non_positive_depth(self) -> None:
        graph = build_dependency_graph([_mod("app.a", [])])
        with self.assertRaises(GraphError) as ctx:
            collapse_graph_by_depth(graph, depth=0)
        self.assertEqual(ctx.exception.code, ErrorCode.GRAPH_INVALID_DEPTH)

    def test_focus_subgraph_keeps_external_deps_and_errors_on_unknown(self) -> None:
        modules = [
            _mod("app.a", [_ref("app.a", "app.b")]),
            _mod("app.b", [_ref("app.b", "app.c"), _ref("app.b", "requests", kind=ImportKind.THIRD_PARTY)]),
            _mod("app.c", [_ref("app.c", "app.d")]),
            _mod("app.d", []),
        ]
        graph = build_dependency_graph(modules, include_external=True)
        focused = focus_subgraph(graph, "app.b", hops=1)

        self.assertEqual(focused.internal_nodes, ("app.a", "app.b", "app.c"))
        self.assertEqual(focused.external_nodes, frozenset({"requests"}))

        with self.assertRaises(GraphError) as ctx:
            focus_subgraph(graph, "app.nope")
        self.assertEqual(ctx.exception.code, ErrorCode.GRAPH_FOCUS_NOT_FOUND)

    def test_cycles_respects_scope_and_handles_deep_chain_iteratively(self) -> None:
        # 3-node cycle + TYPE_CHECKING-only cycle
        modules = [
            _mod("a", [_ref("a", "b")]),
            _mod("b", [_ref("b", "c")]),
            _mod("c", [_ref("c", "a")]),
            _mod("t1", [_ref("t1", "t2", scope=ImportScope.TYPE_CHECKING)]),
            _mod("t2", [_ref("t2", "t1")]),
        ]
        graph = build_dependency_graph(modules)

        runtime_cycles = find_cycles(graph, include_type_checking=False)
        self.assertEqual(len(runtime_cycles), 1)
        self.assertEqual(runtime_cycles[0].nodes, ("a", "b", "c", "a"))

        all_cycles = find_cycles(graph, include_type_checking=True)
        self.assertEqual(len(all_cycles), 2)

        # Deep 400-node chain must not hit recursion limit.
        deep = [
            _mod(f"m{i}", [_ref(f"m{i}", f"m{i + 1}")] if i < 399 else [])
            for i in range(400)
        ]
        deep_graph = build_dependency_graph(deep)
        self.assertEqual(find_cycles(deep_graph), ())

    def test_metrics_computation(self) -> None:
        modules = [
            _mod("app.top", [_ref("app.top", "app.core"), _ref("app.top", "httpx", kind=ImportKind.THIRD_PARTY)]),
            _mod("app.core", []),
            _mod("app.alone", []),
        ]
        graph = build_dependency_graph(modules)
        metrics, summary = compute_metrics(graph)
        by_name = {m.module: m for m in metrics}

        self.assertEqual(by_name["app.top"].afferent_coupling, 0)
        self.assertEqual(by_name["app.top"].efferent_coupling, 1)
        self.assertEqual(by_name["app.top"].external_dependencies, 1)
        self.assertAlmostEqual(by_name["app.top"].instability, 1.0)
        self.assertFalse(by_name["app.top"].is_orphan)

        self.assertEqual(by_name["app.core"].afferent_coupling, 1)
        self.assertAlmostEqual(by_name["app.core"].instability, 0.0)
        self.assertTrue(by_name["app.alone"].is_orphan)

        self.assertEqual(summary.module_count, 3)
        self.assertEqual(summary.orphan_count, 1)
        self.assertEqual(summary.external_dependency_count, 1)
        self.assertEqual(summary.max_fan_in, ("app.core", 1))
        self.assertEqual(summary.max_fan_out, ("app.top", 1))
