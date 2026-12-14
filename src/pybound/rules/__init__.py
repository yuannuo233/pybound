"""Built-in rule registry and runner."""

from __future__ import annotations

from pybound.errors import ErrorCode, PyBoundError, RuleError
from pybound.models.report import Violation
from pybound.rules.base import Rule, RuleContext, RuleResult, matches_pattern
from pybound.rules.cycles import CyclesRule
from pybound.rules.declared_deps import DeclaredDepsRule
from pybound.rules.forbid import ForbidRule
from pybound.rules.layers import LayersRule, resolve_layer_index
from pybound.rules.private import PrivateRule


def get_builtin_rules() -> tuple[Rule, ...]:
    """Return all built-in rules in deterministic execution order."""
    return (
        LayersRule(),
        ForbidRule(),
        CyclesRule(),
        PrivateRule(),
        DeclaredDepsRule(),
    )


def run_rules(ctx: RuleContext, rules: tuple[Rule, ...] | None = None) -> RuleResult:
    """Run all provided rules (or built-ins) and merge deterministic results."""
    active_rules = rules if rules is not None else get_builtin_rules()
    all_violations: list[Violation] = []
    total_suppressed = 0

    for rule in active_rules:
        try:
            res = rule.evaluate(ctx)
        except PyBoundError:
            raise
        except Exception as exc:
            raise RuleError(
                f"Rule {rule.rule_id} ({rule.rule_name}) raised {type(exc).__name__}: {exc}",
                code=ErrorCode.RULE_EXECUTION_ERROR,
                stage="rules",
                context={"rule_id": rule.rule_id, "rule_name": rule.rule_name},
                hint="This is a bug in pybound or in a custom rule. Re-run with --trace for the full traceback.",
            ) from exc
        all_violations.extend(res.violations)
        total_suppressed += res.suppressed_count

    all_violations.sort(
        key=lambda v: (
            str(v.file_path or ""),
            v.line or 0,
            v.rule_id,
            v.source_module,
            v.target_module or "",
        )
    )
    return RuleResult(violations=tuple(all_violations), suppressed_count=total_suppressed)


__all__ = [
    "CyclesRule",
    "DeclaredDepsRule",
    "ForbidRule",
    "LayersRule",
    "PrivateRule",
    "Rule",
    "RuleContext",
    "RuleResult",
    "get_builtin_rules",
    "matches_pattern",
    "resolve_layer_index",
    "run_rules",
]
