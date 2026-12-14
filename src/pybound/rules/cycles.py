"""R003: Circular dependency detection between internal modules.

Cycles are computed once by the engine in the graph stage and handed in via
``RuleContext.cycles``, so rule R003 and ``pybound graph`` always agree and
``pybound.rules`` does not need to depend on ``pybound.graph``.
"""

from __future__ import annotations

from pybound.models.graph import CyclePath
from pybound.models.report import Violation
from pybound.rules.base import RuleContext, RuleResult, is_ref_suppressed, parse_severity


def _cycle_is_suppressed(cycle: CyclePath, rule_id: str, rule_name: str) -> bool:
    """Suppress a cycle when any import on its representative path carries a suppression."""
    return any(
        is_ref_suppressed(ref, rule_id, rule_name)
        for edge in cycle.evidence_edges
        for ref in edge.references
    )


class CyclesRule:
    """Reports circular dependency cycles discovered via Tarjan SCC analysis."""

    rule_id = "R003"
    rule_name = "circular-import"

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        cfg = ctx.config.cycles
        if not cfg.enabled:
            return RuleResult()

        severity = parse_severity(cfg.severity)
        violations: list[Violation] = []
        suppressed = 0

        for cycle in ctx.cycles:
            if _cycle_is_suppressed(cycle, self.rule_id, self.rule_name):
                suppressed += 1
                continue

            first_edge = cycle.evidence_edges[0] if cycle.evidence_edges else None
            first_ref = first_edge.references[0] if (first_edge and first_edge.references) else None
            source_mod = cycle.nodes[0]
            target_mod = cycle.nodes[1] if len(cycle.nodes) > 1 else None

            extra_note = ""
            if len(cycle.scc_members) > len(cycle.nodes) - 1:
                extra_note = f" (part of a {len(cycle.scc_members)}-module strongly connected component)"

            violations.append(
                Violation(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    severity=severity,
                    message=f"Circular dependency detected: {cycle.display_path}{extra_note}.",
                    source_module=source_mod,
                    target_module=target_mod,
                    file_path=first_ref.file_path if first_ref else None,
                    line=first_ref.line if first_ref else None,
                    col=first_ref.col if first_ref else None,
                    hint=(
                        "Break the cycle by extracting shared types into a lower-level module "
                        "or guarding type-only imports with `if TYPE_CHECKING:`."
                    ),
                )
            )

        return RuleResult(violations=tuple(violations), suppressed_count=suppressed)
