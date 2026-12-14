"""Immutable graph and coupling metric models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from pybound.models.ir import ImportRef, ModuleInfo


@dataclass(frozen=True)
class DependencyEdge:
    """Aggregated directed dependency between two modules with source evidence."""

    source: str
    target: str
    references: tuple[ImportRef, ...] = ()
    is_external: bool = False

    @property
    def has_runtime_ref(self) -> bool:
        """True if at least one reference executes on module import."""
        return any(ref.scope.value not in ("type_checking", "main_guard") for ref in self.references)

    @property
    def has_top_level_ref(self) -> bool:
        """True if at least one reference is an eager top-level import."""
        return any(ref.scope.value == "top_level" for ref in self.references)

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "target": self.target,
            "is_external": self.is_external,
            "reference_count": len(self.references),
            "has_runtime_ref": self.has_runtime_ref,
            "lines": [
                {"file": str(ref.file_path), "line": ref.line, "scope": ref.scope.value}
                for ref in self.references
            ],
        }


@dataclass(frozen=True)
class CyclePath:
    """Detected dependency cycle represented as a closed path [a, b, ..., a]."""

    nodes: tuple[str, ...]
    scc_members: tuple[str, ...]
    evidence_edges: tuple[DependencyEdge, ...] = ()

    @property
    def display_path(self) -> str:
        return " -> ".join(self.nodes)

    def to_dict(self) -> dict[str, object]:
        return {
            "nodes": list(self.nodes),
            "scc_members": list(self.scc_members),
            "display_path": self.display_path,
            "edges": [edge.to_dict() for edge in self.evidence_edges],
        }


@dataclass(frozen=True)
class DependencyGraph:
    """Directed internal (and optional external) module dependency graph."""

    modules: Mapping[str, ModuleInfo]
    edges: tuple[DependencyEdge, ...]
    adjacency: Mapping[str, frozenset[str]]
    reverse_adjacency: Mapping[str, frozenset[str]]
    external_nodes: frozenset[str] = field(default_factory=frozenset)

    def get_edge(self, source: str, target: str) -> DependencyEdge | None:
        for edge in self.edges:
            if edge.source == source and edge.target == target:
                return edge
        return None

    @property
    def internal_nodes(self) -> tuple[str, ...]:
        return tuple(sorted(self.modules.keys()))

    def to_dict(self) -> dict[str, object]:
        return {
            "nodes": list(self.internal_nodes),
            "external_nodes": sorted(self.external_nodes),
            "edges": [edge.to_dict() for edge in self.edges],
        }


@dataclass(frozen=True)
class ModuleMetrics:
    """Robert C. Martin style coupling metrics for one module."""

    module: str
    afferent_coupling: int
    efferent_coupling: int
    external_dependencies: int
    instability: float
    is_orphan: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "module": self.module,
            "ca": self.afferent_coupling,
            "ce": self.efferent_coupling,
            "external_deps": self.external_dependencies,
            "instability": round(self.instability, 4),
            "is_orphan": self.is_orphan,
        }


@dataclass(frozen=True)
class GraphSummary:
    """Project-level graph and coupling statistics."""

    module_count: int
    internal_edge_count: int
    external_dependency_count: int
    cycle_count: int
    orphan_count: int
    average_instability: float
    max_fan_in: tuple[str, int] | None = None
    max_fan_out: tuple[str, int] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "module_count": self.module_count,
            "internal_edge_count": self.internal_edge_count,
            "external_dependency_count": self.external_dependency_count,
            "cycle_count": self.cycle_count,
            "orphan_count": self.orphan_count,
            "average_instability": round(self.average_instability, 4),
            "max_fan_in": (
                {"module": self.max_fan_in[0], "count": self.max_fan_in[1]}
                if self.max_fan_in
                else None
            ),
            "max_fan_out": (
                {"module": self.max_fan_out[0], "count": self.max_fan_out[1]}
                if self.max_fan_out
                else None
            ),
        }
