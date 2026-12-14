"""Dependency graph construction, grouping, and focus-subgraph extraction."""

from __future__ import annotations

from dataclasses import replace

from pybound.errors import ErrorCode, GraphError
from pybound.models import DependencyEdge, DependencyGraph, ModuleInfo
from pybound.models.ir import ImportKind, ImportRef


def make_graph(
    modules: dict[str, ModuleInfo],
    edges: tuple[DependencyEdge, ...] | list[DependencyEdge],
) -> DependencyGraph:
    """Assemble a :class:`DependencyGraph`, deriving adjacency from ``edges``.

    Adjacency maps only contain internal modules; third-party packages appear
    as external edge targets and in ``external_nodes``.
    """
    ordered = sorted(edges, key=lambda edge: (edge.source, edge.target, edge.is_external))
    adjacency: dict[str, set[str]] = {name: set() for name in modules}
    reverse_adjacency: dict[str, set[str]] = {name: set() for name in modules}
    external_nodes: set[str] = set()
    for edge in ordered:
        if edge.is_external:
            external_nodes.add(edge.target)
            continue
        adjacency[edge.source].add(edge.target)
        reverse_adjacency[edge.target].add(edge.source)

    return DependencyGraph(
        modules=dict(modules),
        edges=tuple(ordered),
        adjacency={name: frozenset(adjacency[name]) for name in sorted(adjacency)},
        reverse_adjacency={
            name: frozenset(reverse_adjacency[name]) for name in sorted(reverse_adjacency)
        },
        external_nodes=frozenset(external_nodes),
    )


def _longest_internal_match(target: str, modules_map: dict[str, ModuleInfo]) -> str:
    """Map an internal import target to the longest matching module name.

    ``from pkg.mod import MyClass`` (target ``pkg.mod``) maps exactly;
    ``pkg.mod.sub`` maps to ``pkg.mod`` when the deeper module is unknown.
    """
    if target in modules_map:
        return target
    parts = target.split(".")
    for size in range(len(parts) - 1, 0, -1):
        candidate = ".".join(parts[:size])
        if candidate in modules_map:
            return candidate
    return ""


def build_dependency_graph(
    modules: list[ModuleInfo],
    *,
    include_external: bool = False,
    include_stdlib: bool = False,
) -> DependencyGraph:
    """Build a directed internal (and optionally external) dependency graph.

    Internal edges aggregate all :class:`ImportRef` evidence between two
    modules; self-imports are skipped. External top-level packages become
    external nodes (and edges) when requested via flags.
    """
    modules_map: dict[str, ModuleInfo] = {module.name: module for module in modules}
    # key: (source, target, is_external) -> references; keeps one edge per pair.
    buckets: dict[tuple[str, str, bool], list[ImportRef]] = {}

    for module in sorted(modules_map.values(), key=lambda item: item.name):
        for ref in module.imports:
            top_level = ref.top_level_package
            if ref.kind == ImportKind.INTERNAL and ref.target_module:
                resolved_target = _longest_internal_match(ref.target_module, modules_map)
                if resolved_target and resolved_target != module.name:
                    buckets.setdefault((module.name, resolved_target, False), []).append(ref)
            elif ref.kind == ImportKind.THIRD_PARTY and include_external and top_level:
                buckets.setdefault((module.name, top_level, True), []).append(ref)
            elif ref.kind == ImportKind.STDLIB and include_stdlib and top_level:
                buckets.setdefault((module.name, top_level, True), []).append(ref)

    edges = tuple(
        DependencyEdge(source=source, target=target, references=tuple(refs), is_external=is_external)
        for (source, target, is_external), refs in sorted(buckets.items())
    )
    return make_graph(modules_map, edges)


def restrict_internal_edges(
    graph: DependencyGraph,
    internal_edges: tuple[DependencyEdge, ...],
) -> DependencyGraph:
    """Return a copy of ``graph`` whose internal edges are exactly ``internal_edges``.

    External edges are passed through unchanged.
    """
    kept = list(internal_edges)
    kept.extend(edge for edge in graph.edges if edge.is_external)
    return make_graph(dict(graph.modules), kept)


def collapse_graph_by_depth(graph: DependencyGraph, depth: int) -> DependencyGraph:
    """Collapse internal modules to their first ``depth`` dotted segments.

    Edges landing on the same pair of collapsed nodes are merged (their
    references are concatenated), intra-group edges are dropped, and each
    collapsed group keeps its alphabetically first member as representative.
    """
    if depth < 1:
        raise GraphError(
            "depth must be >= 1",
            code=ErrorCode.GRAPH_INVALID_DEPTH,
            stage="graph",
            context={"depth": depth},
            hint="Pass --depth 1 or higher.",
        )

    collapsed_names = {name: ".".join(name.split(".")[:depth]) for name in graph.modules}

    groups: dict[str, list[str]] = {}
    for name in sorted(graph.modules):
        groups.setdefault(collapsed_names[name], []).append(name)

    representatives: dict[str, ModuleInfo] = {}
    for collapsed, members in sorted(groups.items()):
        first = graph.modules[members[0]]
        representatives[collapsed] = first if first.name == collapsed else replace(first, name=collapsed)

    merged: dict[tuple[str, str, bool], list[ImportRef]] = {}
    for edge in graph.edges:
        source = collapsed_names.get(edge.source, edge.source)
        target = edge.target if edge.is_external else collapsed_names[edge.target]
        if source == target:
            continue
        merged.setdefault((source, target, edge.is_external), []).extend(edge.references)

    edges = tuple(
        DependencyEdge(source=source, target=target, references=tuple(refs), is_external=is_external)
        for (source, target, is_external), refs in sorted(merged.items())
    )
    return make_graph(representatives, edges)


def focus_subgraph(
    graph: DependencyGraph,
    focus_module: str,
    *,
    hops: int = 1,
) -> DependencyGraph:
    """Extract the sub-graph around ``focus_module`` (exact or package prefix).

    Upstream and downstream BFS run up to ``hops`` steps (negative means
    unbounded). External dependencies of the selected modules are kept as
    leaf nodes.
    """
    modules = graph.modules
    focus_matches = [
        name
        for name in sorted(modules)
        if name == focus_module or name.startswith(focus_module + ".")
    ]
    if not focus_matches:
        raise GraphError(
            f"Focus module not found: {focus_module}",
            code=ErrorCode.GRAPH_FOCUS_NOT_FOUND,
            stage="graph",
            context={"focus": focus_module, "known_modules": len(modules)},
            hint="Run 'pybound metrics .' to list discovered module names.",
        )

    selected: set[str] = set(focus_matches)
    frontier = set(focus_matches)
    remaining = hops
    while frontier and remaining != 0:
        if remaining > 0:
            remaining -= 1
        next_frontier: set[str] = set()
        for node in frontier:
            for neighbor in graph.adjacency.get(node, ()):
                if neighbor not in selected:
                    selected.add(neighbor)
                    next_frontier.add(neighbor)
            for neighbor in graph.reverse_adjacency.get(node, ()):
                if neighbor not in selected:
                    selected.add(neighbor)
                    next_frontier.add(neighbor)
        frontier = next_frontier

    new_modules = {name: modules[name] for name in sorted(selected)}
    new_edges = tuple(
        edge
        for edge in graph.edges
        if edge.source in selected and (edge.is_external or edge.target in selected)
    )
    return make_graph(new_modules, new_edges)
