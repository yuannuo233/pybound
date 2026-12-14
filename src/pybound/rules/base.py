"""Shared rule protocol, context, pattern matching, and suppression helpers."""

from __future__ import annotations

from dataclasses import dataclass
import fnmatch
from pathlib import Path
from typing import Protocol, runtime_checkable

from pybound.config.schema import PyBoundConfig
from pybound.models.graph import CyclePath, DependencyGraph
from pybound.models.ir import ImportRef, ImportScope
from pybound.models.report import Severity, Violation


@dataclass(frozen=True)
class RuleContext:
    """Read-only snapshot handed to every rule during evaluation."""

    root_path: Path
    config: PyBoundConfig
    graph: DependencyGraph
    cycles: tuple[CyclePath, ...]


@dataclass(frozen=True)
class RuleResult:
    """Violations and suppression count produced by a single rule."""

    violations: tuple[Violation, ...] = ()
    suppressed_count: int = 0


@runtime_checkable
class Rule(Protocol):
    """Contract implemented by each built-in or custom architecture rule."""

    rule_id: str
    rule_name: str

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        """Inspect ``ctx`` and return violations plus suppressed count."""
        ...


def matches_pattern(module_name: str, pattern: str) -> bool:
    """Match a dotted module name against an exact prefix or glob pattern.

    - Patterns containing glob characters (``*``, ``?``, ``[``) are matched with
      :func:`fnmatch.fnmatchcase`.
    - Plain module names match the module itself and all of its descendants
      (e.g. ``"pkg.domain"`` matches ``"pkg.domain"`` and ``"pkg.domain.order"``).
    """
    if not pattern:
        return False
    if any(ch in pattern for ch in ("*", "?", "[")):
        return fnmatch.fnmatchcase(module_name, pattern)
    return module_name == pattern or module_name.startswith(f"{pattern}.")


def should_skip_by_scope(
    ref: ImportRef,
    *,
    allow_type_checking: bool,
    allow_lazy: bool,
) -> bool:
    """Return True if an import reference is exempted by scope policy."""
    if ref.scope == ImportScope.TYPE_CHECKING and allow_type_checking:
        return True
    if ref.scope == ImportScope.LAZY and allow_lazy:
        return True
    return False


def is_ref_suppressed(ref: ImportRef, *identifiers: str) -> bool:
    """Check whether inline ``# pybound: ignore[...]`` suppresses this rule."""
    if not ref.suppressed_rules:
        return False
    if "*" in ref.suppressed_rules:
        return True
    normalized = {ident.strip().lower() for ident in identifiers if ident}
    return bool(ref.suppressed_rules & normalized)


def parse_severity(raw: str) -> Severity:
    """Convert validated config severity string into a :class:`Severity` enum."""
    return Severity(raw)
