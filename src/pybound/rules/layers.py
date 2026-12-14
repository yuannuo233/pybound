"""R001: Top-down architectural layer boundary enforcement."""

from __future__ import annotations

from pybound.config.schema import LayerRuleConfig
from pybound.models.ir import ImportKind
from pybound.models.report import Violation
from pybound.rules.base import (
    RuleContext,
    RuleResult,
    is_ref_suppressed,
    parse_severity,
    should_skip_by_scope,
)


def _layer_prefix(container: str, layer: str) -> str:
    return f"{container}.{layer}" if container else layer


def resolve_layer_index(module_name: str, rule_cfg: LayerRuleConfig) -> int | None:
    """Find the most specific matching layer index for ``module_name``.

    Returns ``None`` when the module is outside the rule's container or does
    not belong to any declared layer.
    """
    best_index: int | None = None
    best_length = -1
    for idx, layer in enumerate(rule_cfg.layers):
        prefix = _layer_prefix(rule_cfg.container, layer)
        if module_name == prefix or module_name.startswith(f"{prefix}."):
            if len(prefix) > best_length:
                best_index = idx
                best_length = len(prefix)
    return best_index


LAYER_RULE_ID = "R001"
LAYER_RULE_NAME = "layer-violation"


class LayersRule:
    """Enforces top-down layer ordering declared in ``[[layers]]`` entries."""

    rule_id = "R001"
    rule_name = "layer-violation"

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        violations: list[Violation] = []
        suppressed = 0

        for rule_cfg in ctx.config.layers:
            severity = parse_severity(rule_cfg.severity)
            for mod_name in sorted(ctx.graph.modules):
                src_idx = resolve_layer_index(mod_name, rule_cfg)
                if src_idx is None:
                    continue
                mod_info = ctx.graph.modules[mod_name]
                for ref in mod_info.imports:
                    if ref.kind != ImportKind.INTERNAL:
                        continue
                    tgt_idx = resolve_layer_index(ref.target_module, rule_cfg)
                    if tgt_idx is None or tgt_idx == src_idx:
                        continue
                    if should_skip_by_scope(
                        ref,
                        allow_type_checking=rule_cfg.allow_type_checking,
                        allow_lazy=rule_cfg.allow_lazy,
                    ):
                        continue

                    src_layer = rule_cfg.layers[src_idx]
                    tgt_layer = rule_cfg.layers[tgt_idx]
                    message: str | None = None
                    hint: str | None = None

                    if src_idx > tgt_idx:
                        message = (
                            f"Layer rule '{rule_cfg.name}': lower layer '{src_layer}' "
                            f"({mod_name}) must not import higher layer '{tgt_layer}' ({ref.target_module})."
                        )
                        hint = (
                            f"Move shared contracts into '{src_layer}' or below, "
                            f"or invert the dependency via a Protocol/callback."
                        )
                    elif rule_cfg.strict and tgt_idx > src_idx + 1:
                        next_layer = rule_cfg.layers[src_idx + 1]
                        message = (
                            f"Strict layer rule '{rule_cfg.name}': layer '{src_layer}' "
                            f"({mod_name}) skips '{next_layer}' to import '{tgt_layer}' ({ref.target_module})."
                        )
                        hint = f"Route this dependency through the adjacent layer '{next_layer}'."

                    if message is None:
                        continue

                    if is_ref_suppressed(ref, self.rule_id, self.rule_name, rule_cfg.name):
                        suppressed += 1
                        continue

                    violations.append(
                        Violation(
                            rule_id=self.rule_id,
                            rule_name=self.rule_name,
                            severity=severity,
                            message=message,
                            source_module=mod_name,
                            target_module=ref.target_module,
                            file_path=ref.file_path,
                            line=ref.line,
                            col=ref.col,
                            hint=hint,
                        )
                    )

        return RuleResult(violations=tuple(violations), suppressed_count=suppressed)
