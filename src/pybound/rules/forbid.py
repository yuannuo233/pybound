"""R002: Targeted forbidden import rules (internal or third-party)."""

from __future__ import annotations

from pybound.models.ir import ImportKind
from pybound.models.report import Violation
from pybound.rules.base import (
    RuleContext,
    RuleResult,
    is_ref_suppressed,
    matches_pattern,
    parse_severity,
    should_skip_by_scope,
)


class ForbidRule:
    """Enforces explicit ``source -> target`` prohibitions declared in ``[[forbid]]``."""

    rule_id = "R002"
    rule_name = "forbidden-import"

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        violations: list[Violation] = []
        suppressed = 0

        for rule_cfg in ctx.config.forbid:
            severity = parse_severity(rule_cfg.severity)
            for mod_name in sorted(ctx.graph.modules):
                if not matches_pattern(mod_name, rule_cfg.source):
                    continue
                mod_info = ctx.graph.modules[mod_name]
                for ref in mod_info.imports:
                    if ref.kind == ImportKind.UNRESOLVED or not ref.target_module:
                        continue
                    if not matches_pattern(ref.target_module, rule_cfg.target):
                        continue
                    if should_skip_by_scope(
                        ref,
                        allow_type_checking=rule_cfg.allow_type_checking,
                        allow_lazy=rule_cfg.allow_lazy,
                    ):
                        continue
                    if is_ref_suppressed(ref, self.rule_id, self.rule_name, rule_cfg.name):
                        suppressed += 1
                        continue

                    detail = f" Reason: {rule_cfg.reason}" if rule_cfg.reason else ""
                    violations.append(
                        Violation(
                            rule_id=self.rule_id,
                            rule_name=self.rule_name,
                            severity=severity,
                            message=(
                                f"Forbidden rule '{rule_cfg.name}': '{mod_name}' "
                                f"must not import '{ref.target_module}'.{detail}"
                            ),
                            source_module=mod_name,
                            target_module=ref.target_module,
                            file_path=ref.file_path,
                            line=ref.line,
                            col=ref.col,
                            hint=rule_cfg.reason or f"Remove the import of '{ref.target_module}' from '{mod_name}'.",
                        )
                    )

        return RuleResult(violations=tuple(violations), suppressed_count=suppressed)
