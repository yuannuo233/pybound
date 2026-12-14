"""Configuration schema, loader, validator, and template generator."""

from __future__ import annotations

from pybound.config.loader import discover_config_path, load_config
from pybound.config.schema import (
    DEFAULT_EXCLUDES,
    CyclesRuleConfig,
    DeclaredDepsRuleConfig,
    ForbidRuleConfig,
    LayerRuleConfig,
    PrivateRuleConfig,
    PyBoundConfig,
)
from pybound.config.template import render_init_template, write_init_config
from pybound.config.validator import validate_config

__all__ = [
    "CyclesRuleConfig",
    "DEFAULT_EXCLUDES",
    "DeclaredDepsRuleConfig",
    "ForbidRuleConfig",
    "LayerRuleConfig",
    "PrivateRuleConfig",
    "PyBoundConfig",
    "discover_config_path",
    "load_config",
    "render_init_template",
    "validate_config",
    "write_init_config",
]
