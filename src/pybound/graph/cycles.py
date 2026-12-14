"""Circular dependency detection via iterative Tarjan SCC + BFS cycle paths."""

from __future__ import annotations

import fnmatch
from collections import deque
from typing import Any, Iterator

from pybound.models import CyclePath, DependencyEdge, DependencyGraph
from pybound.models.ir import ImportScope


def _module_ignored(name: str, ignore_modules: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in ignore_modules)


def _edge_passes_filters(
    edge: DependencyEdge,
    modules: dict[str, Any],
    *,
    include_type_checking: bool,
    include_lazy: bool,
    ignore_modules: tuple[str, ...],
) -> bool:
    if edge.is_external:
        return False
    if edge.source not in modules or edge.target not in modules:
        return False
    if ignore_modules and (
        _module_ignored(edge.source, ignore_modules)
        or _module_ignored(edge.target, ignore_modules)
    ):
        return False
    if not edge.references:
        return True
    for ref in edge.references:
        if ref.scope == ImportScope.TOP_LEVEL:
            return True
        if ref.scope == ImportScope.TYPE_CHECKING and include_type_checking:
            return True
        if ref.scope == ImportScope.LAZY and include_lazy:
            return True
        # ImportScope.MAIN_GUARD never runs when the module is imported, so
        # it cannot participate in an import-time cycle.
    return False


def _shortest_cycle_path(
    start: str, scc_set: set[str], adjacency: dict[str, list[str]]
) -> tuple[str, ...] | None:
    """BFS shortest simple path from ``start`` back to ``start`` inside the SCC."""
    if not adjacency.get(start):
        return None
    parent: dict[str, str | None] = {start: None}
    queue: deque[str] = deque([start])
    while queue:
        node = queue.popleft()
        for successor in sorted(adjacency[node]):
            if successor not in scc_set:
                continue
            if successor == start and node != start:
                path: list[str] = []
                current: str | None = node
                while current is not None:
                    path.append(current)
                    current = parent[current]
                path.reverse()
                return tuple(path)
            if successor not in parent:
                parent[successor] = node
                queue.append(successor)
    return None


class _TarjanIterator:
    """Helper yielding SCCs via an explicit stack (no recursion)."""

    def __init__(self, adjacency: dict[str, list[str]]) -> None:
        self.adjacency = adjacency
        self.index: dict[str, int] = {}
        self.lowlink: dict[str, int] = {}
        self.on_stack: set[str] = set()
        self.stack: list[str] = []
        self.sccs: list[list[str]] = []
        self._counter = 0
        self._work: list[tuple[str, Iterator[str]]] = []

    def run(self, nodes: list[str]) -> list[list[str]]:
        for root in nodes:
            if root in self.index:
                continue
            self._visit(root)
        return self.sccs

    def _visit(self, root: str) -> None:
        self.index[root] = self.lowlink[root] = self._counter
        self._counter += 1
        self.stack.append(root)
        self.on_stack.add(root)
        self._push(root)
        while self._work:
            node, successors = self._work[-1]
            advanced = False
            for successor in successors:
                if successor not in self.index:
                    self.index[successor] = self.lowlink[successor] = self._counter
                    self._counter += 1
                    self.stack.append(successor)
                    self.on_stack.add(successor)
                    self._push(successor)
                    advanced = True
                    break
                if successor in self.on_stack:
                    self.lowlink[node] = min(self.lowlink[node], self.index[successor])
            if advanced:
                continue
            self._work.pop()
            if self._work:
                self.lowlink[self._work[-1][0]] = min(
                    self.lowlink[self._work[-1][0]], self.lowlink[node]
                )
            if self.lowlink[node] == self.index[node]:
                component: list[str] = []
                while True:
                    member = self.stack.pop()
                    self.on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                self.sccs.append(component)

    def _push(self, node: str) -> None:
        self._work.append((node, iter(sorted(self.adjacency[node]))))


def filter_cycle_edges(
    graph: DependencyGraph,
    *,
    include_type_checking: bool = False,
    include_lazy: bool = True,
    ignore_modules: tuple[str, ...] = (),
) -> tuple[DependencyEdge, ...]:
    """Internal edges that count as real dependencies under a scope policy.

    An edge is kept when at least one of its references is not exempted by
    ``include_type_checking`` / ``include_lazy``; edges without references are
    always kept. Used by :func:`find_cycles` and by graph views so that a
    cycle highlighted in a diagram is exactly a cycle reported by rule R003.
    """
    modules = dict(graph.modules)
    return tuple(
        edge
        for edge in graph.edges
        if _edge_passes_filters(
            edge,
            modules,
            include_type_checking=include_type_checking,
            include_lazy=include_lazy,
            ignore_modules=ignore_modules,
        )
    )


def _canonical_cycle(path: tuple[str, ...]) -> tuple[str, ...]:
    """Rotate a simple cycle so its lexicographically smallest node comes first."""
    min_idx = min(range(len(path)), key=lambda i: path[i])
    return path[min_idx:] + path[:min_idx]


def find_cycles(
    graph: DependencyGraph,
    *,
    include_type_checking: bool = False,
    include_lazy: bool = True,
    ignore_modules: tuple[str, ...] = (),
) -> tuple[CyclePath, ...]:
    """Find a deterministic cycle cover for every non-trivial SCC.

    Edges are filtered by scope (type-checking/lazy/main-guard) and
    ignored-module glob patterns before the iterative Tarjan SCC pass runs, so
    no recursion depth limits are hit.

    For a simple ring SCC, a single closed cycle is returned. For tangled SCCs
    containing multiple joined cycles (e.g., figure-eight components), extra
    shortest cycles are added until every node in the SCC is covered.
    """
    nodes = sorted(modules := dict(graph.modules))
    filtered_edges = filter_cycle_edges(
        graph,
        include_type_checking=include_type_checking,
        include_lazy=include_lazy,
        ignore_modules=ignore_modules,
    )
    adjacency: dict[str, list[str]] = {name: [] for name in nodes}
    for edge in filtered_edges:
        adjacency[edge.source].append(edge.target)

    sccs = _TarjanIterator(adjacency).run(nodes)

    cycles: list[CyclePath] = []
    seen_canonical: set[tuple[str, ...]] = set()
    for component in sccs:
        if len(component) <= 1:
            continue
        scc_set = set(component)
        scc_sorted = tuple(sorted(component))
        covered: set[str] = set()

        for start in scc_sorted:
            if start in covered:
                continue
            path = _shortest_cycle_path(start, scc_set, adjacency)
            if path is None:
                continue
            covered.update(path)
            canonical = _canonical_cycle(path)
            if canonical in seen_canonical:
                continue
            seen_canonical.add(canonical)

            cycle_nodes = (*canonical, canonical[0])
            evidence: list[DependencyEdge] = []
            for position, source in enumerate(canonical):
                target = canonical[position + 1] if position + 1 < len(canonical) else canonical[0]
                edge = graph.get_edge(source, target)
                if edge is not None:
                    evidence.append(edge)
            cycles.append(
                CyclePath(
                    nodes=cycle_nodes,
                    scc_members=scc_sorted,
                    evidence_edges=tuple(evidence),
                )
            )
    return tuple(sorted(cycles, key=lambda cycle: cycle.nodes))
