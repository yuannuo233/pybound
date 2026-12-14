"""Structured error codes and exception hierarchy for fast root-cause diagnosis.

Every exception raised intentionally by pybound carries:
- ``code``: Stable machine-readable ErrorCode (grouped by subsystem E1xx..E6xx).
- ``stage``: Pipeline stage where the failure occurred.
- ``hint``: Concrete remediation advice for the user or maintainer.
- ``context``: Structured key-value metadata for pinpoint debugging.
"""

from __future__ import annotations

from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    """Error codes partitioned strictly by owning subsystem.

    - E1xx: Configuration loading & validation (pybound.config)
    - E2xx: Filesystem discovery & I/O (pybound.scanner.discovery)
    - E3xx: Python source parsing & AST analysis (pybound.scanner.ast_parser)
    - E4xx: Graph construction & algorithm errors (pybound.graph)
    - E5xx: Rule evaluation & configuration mismatch (pybound.rules)
    - E6xx: Report rendering & CLI output errors (pybound.reporters / pybound.cli)
    """

    CONFIG_NOT_FOUND = "E101"
    CONFIG_PARSE_ERROR = "E102"
    CONFIG_VALIDATION_ERROR = "E103"
    CONFIG_INIT_EXISTS = "E104"
    CONFIG_IO_ERROR = "E105"

    TARGET_NOT_FOUND = "E201"
    DISCOVERY_IO_ERROR = "E202"
    NO_PYTHON_FILES = "E203"

    SOURCE_READ_ERROR = "E301"
    SYNTAX_PARSE_ERROR = "E302"

    GRAPH_FOCUS_NOT_FOUND = "E401"
    GRAPH_INVALID_DEPTH = "E402"

    RULE_CONFIG_INVALID = "E501"
    RULE_EXECUTION_ERROR = "E502"

    UNKNOWN_FORMAT = "E601"
    OUTPUT_WRITE_ERROR = "E602"


class PyBoundError(Exception):
    """Base exception for all predictable pybound failures."""

    default_code: ErrorCode = ErrorCode.CONFIG_VALIDATION_ERROR
    default_stage: str = "unknown"

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode | None = None,
        stage: str | None = None,
        hint: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.stage = stage or self.default_stage
        self.hint = hint
        self.context: dict[str, Any] = dict(context) if context else {}

    def format_diagnostic(self) -> str:
        """Render a single-glance diagnostic string showing code, stage, context, and hint."""
        lines = [f"[{self.code.value}] ({self.stage}) {self.message}"]
        if self.context:
            ctx_parts = ", ".join(f"{k}={v!r}" for k, v in sorted(self.context.items()))
            lines.append(f"  context: {ctx_parts}")
        if self.hint:
            lines.append(f"  hint: {self.hint}")
        return "\n".join(lines)


class ConfigError(PyBoundError):
    """Raised when configuration cannot be located, parsed, or validated."""

    default_code = ErrorCode.CONFIG_VALIDATION_ERROR
    default_stage = "config"


class DiscoveryError(PyBoundError):
    """Raised when target discovery encounters invalid paths or unreadable trees."""

    default_code = ErrorCode.DISCOVERY_IO_ERROR
    default_stage = "discover"


class ParseError(PyBoundError):
    """Raised when a Python source file cannot be read or parsed."""

    default_code = ErrorCode.SYNTAX_PARSE_ERROR
    default_stage = "parse"


class GraphError(PyBoundError):
    """Raised on invalid graph queries (e.g., unknown focus module or bad depth)."""

    default_code = ErrorCode.GRAPH_FOCUS_NOT_FOUND
    default_stage = "graph"


class RuleError(PyBoundError):
    """Raised when a rule receives invalid parameters or fails unexpectedly."""

    default_code = ErrorCode.RULE_EXECUTION_ERROR
    default_stage = "rules"


class OutputError(PyBoundError):
    """Raised when formatting or writing an output artifact fails."""

    default_code = ErrorCode.OUTPUT_WRITE_ERROR
    default_stage = "report"
