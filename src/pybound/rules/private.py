"""R004: Prevent cross-package imports of private (_prefixed) modules."""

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


def _private_owner_package(target_module: str) -> tuple[str, str] | None:
    """Return ``(owner_package, private_segment)`` if ``target_module`` enters a private path.

    Dunder segments such as ``__init__`` or ``__main__`` are not considered private.
    """
    parts = target_module.split(".")
    for idx, segment in enumerate(parts):
        if segment.startswith("_") and not (segment.startswith("__") and segment.endswith("__")):
            owner = ".".join(parts[:idx])
            return owner, segment
    return None


def _is_ignored(module_name: str, patterns: tuple[str, ...]) -> bool:
    return any(matches_pattern(module_name, pat) for pat in patterns)


class PrivateRule:
    """Forbids importing ``_private`` modules from outside their owning package."""

    rule_id = "R004"
    rule_name = "private-import"

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        cfg = ctx.config.private
        if not cfg.enabled:
            return RuleResult()

        severity = parse_severity(cfg.severity)
        violations: list[Violation] = []
        suppressed = 0

        for mod_name in sorted(ctx.graph.modules):
            if _is_ignored(mod_name, cfg.ignore_modules):
                continue
            mod_info = ctx.graph.modules[mod_name]
            for ref in mod_info.imports:
                if ref.kind != ImportKind.INTERNAL:
                    continue
                if _is_ignored(ref.target_module, cfg.ignore_modules):
                    continue
                owner_info = _private_owner_package(ref.target_module)
                if owner_info is None:
                    continue
                owner_package, private_segment = owner_info

                if owner_package:
                    if mod_name == owner_package or mod_name.startswith(f"{owner_package}."):
                        continue
                if cfg.allow_same_top_level:
                    src_top = mod_name.split(".", 1)[0]
                    tgt_top = ref.target_module.split(".", 1)[0]
                    if src_top == tgt_top:
                        continue

                if should_skip_by_scope(
                    ref,
                    allow_type_checking=cfg.allow_type_checking,
                    allow_lazy=False,
                ):
                    continue
                if is_ref_suppressed(ref, self.rule_id, self.rule_name):
                    suppressed += 1
                    continue

                owner_label = owner_package or "<root>"
                violations.append(
                    Violation(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        severity=severity,
                        message=(
                            f"Module '{mod_name}' imports private module '{ref.target_module}' "
                            f"(owned by package '{owner_label}')."
                        ),
                        source_module=mod_name,
                        target_module=ref.target_module,
                        file_path=ref.file_path,
                        line=ref.line,
                        col=ref.col,
                        hint=(
                            f"Import from the public API of '{owner_label}' instead of accessing "
                            f"private member '{private_segment}'."
                        ),
                    )
                )

        return RuleResult(violations=tuple(violations), suppressed_count=suppressed)
