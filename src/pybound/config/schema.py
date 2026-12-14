"""Typed configuration schema for pybound."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# Discovery defaults live with the scanner; configuration reuses them.
from pybound.scanner.discovery import DEFAULT_EXCLUDES


@dataclass(frozen=True)
class LayerRuleConfig:
    """Enforces top-down architectural layers inside a container package.

    ``layers`` are listed from highest (entry) to lowest (foundation).
    A lower layer may never import from a higher layer.
    When ``strict=True``, a layer may only import from the immediately adjacent
    lower layer (plus itself).
    """

    name: str
    layers: tuple[str, ...]
    container: str = ""
    strict: bool = False
    allow_type_checking: bool = True
    allow_lazy: bool = False
    severity: str = "error"


@dataclass(frozen=True)
class ForbidRuleConfig:
    """Forbids imports matching ``source`` -> ``target`` glob patterns."""

    name: str
    source: str
    target: str
    reason: str = ""
    allow_type_checking: bool = False
    allow_lazy: bool = False
    severity: str = "error"


@dataclass(frozen=True)
class CyclesRuleConfig:
    """Controls circular dependency detection.

    ``allow_*`` describes what the architecture permits; ``include_*`` is the
    same policy expressed for the graph layer, which asks which imports
    *count* as real dependencies.
    """

    enabled: bool = True
    allow_type_checking: bool = True
    allow_lazy: bool = False
    ignore_modules: tuple[str, ...] = ()
    severity: str = "error"

    @property
    def include_type_checking(self) -> bool:
        """True when imports under ``if TYPE_CHECKING:`` may form cycles."""
        return not self.allow_type_checking

    @property
    def include_lazy(self) -> bool:
        """True when function-level imports may form cycles."""
        return not self.allow_lazy


@dataclass(frozen=True)
class PrivateRuleConfig:
    """Forbids importing private (_prefixed) modules from outside their parent package."""

    enabled: bool = True
    allow_same_top_level: bool = False
    allow_type_checking: bool = False
    ignore_modules: tuple[str, ...] = ()
    severity: str = "error"


@dataclass(frozen=True)
class DeclaredDepsRuleConfig:
    """Checks third-party imports against dependencies declared in pyproject.toml."""

    enabled: bool = False
    pyproject_path: str = "pyproject.toml"
    include_optional_groups: tuple[str, ...] = ()
    ignore_packages: tuple[str, ...] = ()
    package_aliases: dict[str, str] = field(default_factory=dict)
    allow_type_checking: bool = True
    severity: str = "warning"


@dataclass(frozen=True)
class PyBoundConfig:
    """Complete validated configuration for an analysis run."""

    source_roots: tuple[str, ...] = ()
    exclude: tuple[str, ...] = DEFAULT_EXCLUDES
    ignore_syntax_errors: bool = False
    layers: tuple[LayerRuleConfig, ...] = ()
    forbid: tuple[ForbidRuleConfig, ...] = ()
    cycles: CyclesRuleConfig = field(default_factory=CyclesRuleConfig)
    private: PrivateRuleConfig = field(default_factory=PrivateRuleConfig)
    declared_deps: DeclaredDepsRuleConfig = field(default_factory=DeclaredDepsRuleConfig)
    config_path: Path | None = None
