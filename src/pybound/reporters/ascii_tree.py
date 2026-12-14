"""ASCII dependency-tree graph formatter for terminals."""

from __future__ import annotations

from pybound.models.graph import CyclePath, DependencyGraph


class AsciiGraphFormatter:
    """Lists each internal module and its outgoing edges with tree glyphs."""

    def format_graph(
        self,
        graph: DependencyGraph,
        cycles: tuple[CyclePath, ...] = (),
    ) -> str:
        cycle_edges = self._cycle_edge_set(cycles)
        lines: list[str] = ["Dependency Graph", ""]

        for module in sorted(graph.internal_nodes):
            edges = sorted(
                (edge for edge in graph.edges if edge.source == module),
                key=lambda edge: edge.target,
            )
            lines.append(module)
            if not edges:
                lines.append("└── (no dependencies)")
                lines.append("")
                continue
            for position, edge in enumerate(edges):
                is_last_edge = position == len(edges) - 1
                glyph = "└──" if is_last_edge else "├──"
                annotations: list[str] = []
                if (edge.source, edge.target) in cycle_edges:
                    annotations.append("CYCLE")
                if edge.is_external:
                    annotations.append("ext")
                suffix = f"  [{', '.join(annotations)}]" if annotations else ""
                lines.append(f"{glyph} {edge.target}{suffix}")
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def _cycle_edge_set(self, cycles: tuple[CyclePath, ...]) -> set[tuple[str, str]]:
        edges: set[tuple[str, str]] = set()
        for cycle in cycles:
            if cycle.evidence_edges:
                for edge in cycle.evidence_edges:
                    edges.add((edge.source, edge.target))
                continue
            nodes = list(cycle.nodes)
            if len(nodes) < 2:
                continue
            for index in range(len(nodes) - 1):
                edges.add((nodes[index], nodes[index + 1]))
            edges.add((nodes[-1], nodes[0]))
        return edges
