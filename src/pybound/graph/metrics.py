"""Robert C. Martin style coupling metrics and project-level graph summary."""

from __future__ import annotations

from pybound.models import DependencyGraph, GraphSummary, ModuleMetrics
from pybound.models.ir import ImportKind


def compute_metrics(
    graph: DependencyGraph,
    cycles: tuple = (),
) -> tuple[tuple[ModuleMetrics, ...], GraphSummary]:
    """Compute per-module ca/ce/instability metrics and an aggregate summary."""
    metrics: list[ModuleMetrics] = []
    third_party_packages: set[str] = set()

    for name in sorted(graph.modules):
        module = graph.modules[name]
        efferent = graph.adjacency.get(name, frozenset())
        afferent = graph.reverse_adjacency.get(name, frozenset())
        external_dependencies = {
            ref.top_level_package
            for ref in module.imports
            if ref.kind == ImportKind.THIRD_PARTY and ref.top_level_package
        }
        third_party_packages |= external_dependencies
        total = len(afferent) + len(efferent)
        instability = len(efferent) / total if total > 0 else 0.0
        metrics.append(
            ModuleMetrics(
                module=name,
                afferent_coupling=len(afferent),
                efferent_coupling=len(efferent),
                external_dependencies=len(external_dependencies),
                instability=instability,
                is_orphan=len(afferent) == 0 and len(efferent) == 0,
            )
        )

    internal_edge_count = sum(1 for edge in graph.edges if not edge.is_external)
    orphan_count = sum(1 for metric in metrics if metric.is_orphan)
    average_instability = (
        sum(metric.instability for metric in metrics) / len(metrics)
        if metrics
        else 0.0
    )

    max_fan_in: tuple[str, int] | None = None
    max_fan_out: tuple[str, int] | None = None
    for metric in metrics:  # metrics are name-sorted: ties keep the smallest name
        if max_fan_in is None or metric.afferent_coupling > max_fan_in[1]:
            max_fan_in = (metric.module, metric.afferent_coupling)
        if max_fan_out is None or metric.efferent_coupling > max_fan_out[1]:
            max_fan_out = (metric.module, metric.efferent_coupling)

    summary = GraphSummary(
        module_count=len(graph.modules),
        internal_edge_count=internal_edge_count,
        external_dependency_count=len(third_party_packages),
        cycle_count=len(cycles),
        orphan_count=orphan_count,
        average_instability=average_instability,
        max_fan_in=max_fan_in,
        max_fan_out=max_fan_out,
    )
    return tuple(metrics), summary
