"""Mermaid flowchart graph formatter."""

from __future__ import annotations

from pybound.models.graph import CyclePath, DependencyGraph

_DEFAULT_DIRECTIONS = ("TB", "TD", "LR", "BT", "RL")
_EXTERNAL_CLASS = "ext"


def _safe_label(label: str) -> str:
    escaped = label.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


class MermaidFormatter:
    """Renders a dependency graph as a valid Mermaid flowchart."""

    def __init__(self, direction: str = "TD") -> None:
        normalized = direction.strip().upper()
        if normalized not in _DEFAULT_DIRECTIONS:
            raise ValueError(
                f"unsupported Mermaid direction {direction!r}; "
                f"expected one of {', '.join(_DEFAULT_DIRECTIONS)}"
            )
        self.direction = normalized

    def format_graph(
        self,
        graph: DependencyGraph,
        cycles: tuple[CyclePath, ...] = (),
    ) -> str:
        nodes, node_ids = self._node_table(graph)
        cycle_edges = self._cycle_edge_set(cycles)
        emitted: list[tuple[str, str]] = []

        lines: list[str] = [f"graph {self.direction}"]
        for node_id, label in nodes:
            lines.append(f"  {node_id}[{label}]")

        external_ids = sorted(
            node_ids[node] for node in graph.external_nodes if node in node_ids
        )
        if external_ids:
            lines.append(
                f"  classDef {_EXTERNAL_CLASS} stroke-dasharray: 5 5,"
                " fill:#f1f5f9,stroke:#64748b,color:#334155"
            )
            for node_id in external_ids:
                lines.append(f"  class {node_id} {_EXTERNAL_CLASS};")

        for edge in sorted(graph.edges, key=lambda item: (item.source, item.target)):
            source, target = edge.source, edge.target
            source_id = node_ids.get(source)
            target_id = node_ids.get(target)
            if source_id is None or target_id is None:
                continue
            lines.append(f"  {source_id} --> {target_id};")
            emitted.append((source, target))

        link_styles: list[str] = []
        seen_styles: set[str] = set()
        for index, (source, target) in enumerate(emitted):
            if (source, target) in cycle_edges and f"{source}->{target}" not in seen_styles:
                seen_styles.add(f"{source}->{target}")
                link_styles.append(
                    f"  linkStyle {index} stroke:#e11d48,stroke-width:2px;"
                )
        lines.extend(link_styles)

        return "\n".join(lines)

    def _node_table(self, graph: DependencyGraph) -> tuple[list[tuple[str, str]], dict[str, str]]:
        ordered_nodes = sorted(graph.internal_nodes)
        external = sorted(graph.external_nodes)
        entries = [(name, name) for name in ordered_nodes] + [
            (name, name) for name in external if name not in graph.modules
        ]
        node_ids: dict[str, str] = {}
        labels: list[tuple[str, str]] = []
        for index, (name, label) in enumerate(entries):
            node_id = f"n{index}"
            node_ids[name] = node_id
            labels.append((node_id, _safe_label(label)))
        return labels, node_ids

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
