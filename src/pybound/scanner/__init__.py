"""Scanner subsystem: module discovery, AST import parsing, and classification."""

from __future__ import annotations

from pybound.scanner.ast_parser import parse_module_imports
from pybound.scanner.classifier import classify_modules
from pybound.scanner.discovery import (
    DEFAULT_EXCLUDES,
    DiscoveredFile,
    discover_modules,
    discover_modules_with_warnings,
    resolve_source_roots,
)

__all__ = [
    "DEFAULT_EXCLUDES",
    "DiscoveredFile",
    "classify_modules",
    "discover_modules",
    "discover_modules_with_warnings",
    "parse_module_imports",
    "resolve_source_roots",
]
