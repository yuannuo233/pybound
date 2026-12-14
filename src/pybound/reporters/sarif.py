"""SARIF v2.1.0 report formatter for CI integrations."""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

from pybound.models.report import AnalysisReport, Severity, Violation

_SARIF_SCHEMA = (
    "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/"
    "master/Schemata/sarif-schema-2.1.0.json"
)

_BUILTIN_RULES: dict[str, dict[str, str]] = {
    "R001": {
        "name": "layer-violation",
        "shortDescription": "Import crosses architectural layers downward.",
    },
    "R002": {
        "name": "forbidden-import",
        "shortDescription": "Import matches a configured forbidden edge.",
    },
    "R003": {
        "name": "circular-import",
        "shortDescription": "Modules form a dependency cycle.",
    },
    "R004": {
        "name": "private-import",
        "shortDescription": "Private (_prefixed) module imported across packages.",
    },
    "R005": {
        "name": "undeclared-dependency",
        "shortDescription": "Third-party import missing from declared dependencies.",
    },
}

_LEVEL_MAP = {
    Severity.ERROR: "error",
    Severity.WARNING: "warning",
    Severity.INFO: "note",
}


def _relative_path(path: str, root_path: str) -> str:
    """Best-effort RFC 3986 percent-encoded POSIX URI relative to the analysis root."""
    normalized_path = path.replace("\\", "/")
    normalized_root = root_path.replace("\\", "/")
    try:
        relative = PurePosixPath(normalized_path).relative_to(
            PurePosixPath(normalized_root)
        )
        posix_path = relative.as_posix()
    except (TypeError, ValueError):
        posix_path = normalized_path
    # Keep every RFC 3986 path character; encode spaces, ``#``, ``?``, ``%`` and non-ASCII.
    return quote(posix_path, safe="/-._~!$&'()*+,;=:@")


def _normal_level(severity: Any) -> str:
    try:
        normalized = severity if isinstance(severity, Severity) else Severity(str(severity))
    except ValueError:
        normalized = Severity.ERROR
    return _LEVEL_MAP.get(normalized, "warning")


def _safe_rule_name(rule_id: str, fallback: str) -> str:
    name = fallback.replace("-", "_").replace(" ", "_").strip("_").lower()
    if not name:
        name = rule_id.lower().lstrip("r") or "custom_rule"
    return name or "custom_rule"


class SarifReporter:
    """Converts an :class:`AnalysisReport` into SARIF v2.1.0 JSON."""

    def format_report(self, report: AnalysisReport) -> str:
        results = [self._result(violation, str(report.root_path)) for violation in report.violations]
        sarif = {
            "$schema": _SARIF_SCHEMA,
            "version": "2.1.0",
            "runs": [
                {
                    "tool": {
                        "driver": {
                            "name": "pybound",
                            "semanticVersion": report.tool_version,
                            "rules": self._collect_rules(report),
                        }
                    },
                    "results": results,
                }
            ],
        }
        return json.dumps(sarif, indent=2, ensure_ascii=False)

    def _collect_rules(self, report: AnalysisReport) -> list[dict[str, Any]]:
        rules: dict[str, dict[str, Any]] = {}
        for rule_id, metadata in _BUILTIN_RULES.items():
            rules[rule_id] = {
                "id": rule_id,
                # SARIF restricts `name` to [A-Za-z_][A-Za-z0-9_]*; keep rule_id as the stable key.
                "name": _safe_rule_name(rule_id, metadata["name"]),
                "shortDescription": {"text": metadata["shortDescription"]},
            }
        for violation in report.violations:
            rule_id = violation.rule_id
            if rule_id in rules:
                continue
            rules[rule_id] = {
                "id": rule_id,
                "name": _safe_rule_name(rule_id, violation.rule_name),
                "shortDescription": {"text": violation.message},
            }
        return list(rules.values())

    def _result(self, violation: Violation, root_path: str) -> dict[str, Any]:
        location: dict[str, Any] = {"physicalLocation": {}}
        if violation.file_path is not None:
            location["physicalLocation"]["artifactLocation"] = {
                "uri": _relative_path(str(violation.file_path), root_path)
            }
        if violation.line is not None:
            region: dict[str, Any] = {"startLine": violation.line}
            if violation.col is not None:
                region["startColumn"] = violation.col + 1
            location["physicalLocation"]["region"] = region

        entry: dict[str, Any] = {
            "ruleId": violation.rule_id,
            "level": _normal_level(violation.severity),
            "message": {"text": violation.message},
            "locations": [location],
        }
        if violation.hint:
            entry["properties"] = {"hint": violation.hint}
        return entry


__all__ = ["SarifReporter"]
