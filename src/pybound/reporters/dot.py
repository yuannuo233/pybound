"""Graphviz DOT graph formatter."""

from __future__ import annotations

from pybound.models.graph import CyclePath, DependencyGraph


def _safe_label(label: str) -> str:
    escaped = label.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\n", "\\n")
    return f'"{escaped}"'


class DotFormatter:
    """Renders a dependency graph as a clean Graphviz ``digraph``."""

    def format_graph(
        self,
        graph: DependencyGraph,
        cycles: tuple[CyclePath, ...] = (),
    ) -> str:
        nodes = sorted(graph.internal_nodes)
        external = sorted(graph.external_nodes)
        external_set = set(external)
        cycle_edges = self._cycle_edge_set(cycles)

        lines: list[str] = ["digraph pybound {", "  rankdir=LR;", "  node [shape=box, fontname=Helvetica];"]
        for name in nodes:
            lines.append(f'  "{name}";')
        external_node_ids = sorted(
            name for name in external if name not in graph.modules
        )
        for name in external_node_ids:
            lines.append(
                f'  "{name}" [style=dashed, color=gray, fontcolor=gray];'
            )

        for edge in sorted(
            graph.edges, key=lambda item: (item.source, item.target)
        ):
            source = edge.source
            target = edge.target
            if source not in graph.modules and source not in external_set:
                continue
            if target not in graph.modules and target not in external_set:
                continue
            attrs = []
            if source in external_set:
                attrs.append("style=dashed")
            if target in external_set:
                attrs.append("style=dashed")
            if (source, target) in cycle_edges:
                attrs.extend(['color="#e11d48"', "penwidth=2.0", "label=\"cycle\""])
            attr_text = ", ".join(attrs)
            if attr_text:
                lines.append(f'  "{source}" -> "{target}" [{attr_text}];')
            else:
                lines.append(f'  "{source}" -> "{target}";')

        lines.append("}")
        return "\n".join(lines)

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
