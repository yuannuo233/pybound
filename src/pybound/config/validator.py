"""Validate raw TOML data and build a typed ``PyBoundConfig``.

Every failure is reported with the exact TOML key that caused it (for example
``layers[1].layers``) so a configuration mistake takes seconds to fix instead
of a debugging session.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, NoReturn

from pybound.config.schema import (
    DEFAULT_EXCLUDES,
    CyclesRuleConfig,
    DeclaredDepsRuleConfig,
    ForbidRuleConfig,
    LayerRuleConfig,
    PrivateRuleConfig,
    PyBoundConfig,
)
from pybound.errors import ConfigError, ErrorCode
from pybound.models.report import Severity

_ROOT_KEYS = frozenset(
    {
        "source_roots",
        "exclude",
        "ignore_syntax_errors",
        "layers",
        "forbid",
        "cycles",
        "private",
        "declared_deps",
    }
)
_LAYER_KEYS = frozenset(
    {
        "name",
        "layers",
        "container",
        "strict",
        "allow_type_checking",
        "allow_lazy",
        "severity",
    }
)
_FORBID_KEYS = frozenset(
    {
        "name",
        "source",
        "target",
        "reason",
        "allow_type_checking",
        "allow_lazy",
        "severity",
    }
)
_CYCLES_KEYS = frozenset({"enabled", "allow_type_checking", "allow_lazy", "ignore_modules", "severity"})
_PRIVATE_KEYS = frozenset({"enabled", "allow_same_top_level", "allow_type_checking", "ignore_modules", "severity"})
_DECLARED_DEPS_KEYS = frozenset(
    {
        "enabled",
        "pyproject_path",
        "include_optional_groups",
        "ignore_packages",
        "package_aliases",
        "allow_type_checking",
        "severity",
    }
)


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "table"
    return type(value).__name__


class _Checker:
    """Validate one TOML table while remembering its key path for error messages."""

    def __init__(self, data: dict[str, Any], where: str, config_path: Path | None) -> None:
        self._data = data
        self._where = where
        self._config_path = config_path

    def fail(
        self,
        key: str,
        message: str,
        *,
        value: Any = None,
        hint: str | None = None,
    ) -> NoReturn:
        full_key = f"{self._where}.{key}" if self._where else key
        context: dict[str, Any] = {"config_key": full_key}
        if self._config_path is not None:
            context["path"] = str(self._config_path)
        if value is not None:
            context["value"] = repr(value)[:120]
        raise ConfigError(
            f"Invalid configuration: {full_key} {message}",
            code=ErrorCode.CONFIG_VALIDATION_ERROR,
            stage="config",
            context=context,
            hint=hint,
        )

    def child_key(self, key: str) -> str:
        return f"{self._where}.{key}" if self._where else key

    def no_unknown_keys(self, allowed: frozenset[str]) -> None:
        for key in self._data:
            if key in allowed:
                continue
            close = difflib.get_close_matches(key, allowed, n=1)
            hint = (
                f"Did you mean '{close[0]}'?"
                if close
                else f"Allowed keys: {', '.join(sorted(allowed))}."
            )
            self.fail(key, "is not a recognized option", hint=hint)

    def optional_table(self, key: str) -> _Checker | None:
        if key not in self._data:
            return None
        value = self._data[key]
        if not isinstance(value, dict):
            self.fail(key, f"must be a table, got {_type_name(value)}", value=value)
        return _Checker(value, self.child_key(key), self._config_path)

    def table_list(self, key: str) -> list[_Checker]:
        if key not in self._data:
            return []
        value = self._data[key]
        if not isinstance(value, list):
            self.fail(key, f"must be an array of tables, got {_type_name(value)}", value=value)
        checkers: list[_Checker] = []
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                self.fail(f"{key}[{index}]", f"must be a table, got {_type_name(item)}", value=item)
            checkers.append(_Checker(item, f"{self.child_key(key)}[{index}]", self._config_path))
        return checkers

    def string(
        self,
        key: str,
        *,
        default: str | None = None,
        required: bool = False,
        allow_empty: bool = False,
    ) -> str:
        if key not in self._data:
            if required:
                self.fail(key, "is required", hint="Add the key to the table reported above.")
            return default or ""
        value = self._data[key]
        if not isinstance(value, str):
            self.fail(key, f"must be a string, got {_type_name(value)}", value=value)
        if not value and not allow_empty:
            self.fail(key, "must not be empty", value=value)
        return value

    def string_list(self, key: str, *, default: tuple[str, ...] = (), allow_empty: bool = True) -> tuple[str, ...]:
        if key not in self._data:
            return default
        value = self._data[key]
        if not isinstance(value, list):
            self.fail(key, f"must be an array of strings, got {_type_name(value)}", value=value)
        items: list[str] = []
        for index, item in enumerate(value):
            if not isinstance(item, str) or not item:
                self.fail(f"{key}[{index}]", f"must be a non-empty string, got {_type_name(item)}", value=item)
            items.append(item)
        if not items and not allow_empty:
            self.fail(key, "must not be empty", value=value)
        return tuple(items)

    def string_table(self, key: str) -> dict[str, str]:
        if key not in self._data:
            return {}
        value = self._data[key]
        if not isinstance(value, dict):
            self.fail(key, f"must be a table of string -> string, got {_type_name(value)}", value=value)
        mapping: dict[str, str] = {}
        for name, alias in value.items():
            if not isinstance(alias, str) or not alias:
                self.fail(f"{key}.{name}", f"must be a non-empty string, got {_type_name(alias)}", value=alias)
            mapping[name] = alias
        return mapping

    def boolean(self, key: str, *, default: bool = False) -> bool:
        if key not in self._data:
            return default
        value = self._data[key]
        if not isinstance(value, bool):
            self.fail(key, f"must be a boolean, got {_type_name(value)}", value=value)
        return value

    def severity(self, key: str, *, default: str) -> str:
        if key not in self._data:
            return default
        value = self._data[key]
        if not isinstance(value, str):
            self.fail(key, f"must be a string, got {_type_name(value)}", value=value)
        if value not in {severity.value for severity in Severity}:
            self.fail(
                key,
                f"must be one of: {', '.join(severity.value for severity in Severity)}; got {value!r}",
                value=value,
            )
        return value


def _ensure_unique(checker: _Checker, key: str, values: tuple[str, ...]) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            checker.fail(key, f"contains duplicate entry {value!r}", value=values)
        seen.add(value)


def _ensure_unique_rule_name(checker: _Checker, name: str, seen: set[str]) -> None:
    if name in seen:
        checker.fail("name", f"is already used by another rule: {name!r}", value=name, hint="Rule names must be unique.")
    seen.add(name)


def validate_config(data: dict[str, Any], *, config_path: Path | None = None) -> PyBoundConfig:
    """Turn the mapping produced by ``tomllib`` into a validated ``PyBoundConfig``.

    Raises :class:`~pybound.errors.ConfigError` (``E103``) pointing at the
    offending key on the first problem found.
    """
    root = _Checker(data, "", config_path)
    root.no_unknown_keys(_ROOT_KEYS)

    rule_names: set[str] = set()
    layer_rules: list[LayerRuleConfig] = []
    for checker in root.table_list("layers"):
        checker.no_unknown_keys(_LAYER_KEYS)
        name = checker.string("name", required=True)
        layer_names = checker.string_list("layers", allow_empty=False)
        _ensure_unique(checker, "layers", layer_names)
        _ensure_unique_rule_name(checker, name, rule_names)
        layer_rules.append(
            LayerRuleConfig(
                name=name,
                layers=layer_names,
                container=checker.string("container", allow_empty=True),
                strict=checker.boolean("strict"),
                allow_type_checking=checker.boolean("allow_type_checking", default=True),
                allow_lazy=checker.boolean("allow_lazy"),
                severity=checker.severity("severity", default="error"),
            )
        )

    forbid_rules: list[ForbidRuleConfig] = []
    for checker in root.table_list("forbid"):
        checker.no_unknown_keys(_FORBID_KEYS)
        name = checker.string("name", required=True)
        _ensure_unique_rule_name(checker, name, rule_names)
        forbid_rules.append(
            ForbidRuleConfig(
                name=name,
                source=checker.string("source", required=True),
                target=checker.string("target", required=True),
                reason=checker.string("reason", allow_empty=True),
                allow_type_checking=checker.boolean("allow_type_checking"),
                allow_lazy=checker.boolean("allow_lazy"),
                severity=checker.severity("severity", default="error"),
            )
        )

    cycles = CyclesRuleConfig()
    if (cycles_checker := root.optional_table("cycles")) is not None:
        cycles_checker.no_unknown_keys(_CYCLES_KEYS)
        cycles = CyclesRuleConfig(
            enabled=cycles_checker.boolean("enabled", default=True),
            allow_type_checking=cycles_checker.boolean("allow_type_checking", default=True),
            allow_lazy=cycles_checker.boolean("allow_lazy"),
            ignore_modules=cycles_checker.string_list("ignore_modules"),
            severity=cycles_checker.severity("severity", default="error"),
        )

    private = PrivateRuleConfig()
    if (private_checker := root.optional_table("private")) is not None:
        private_checker.no_unknown_keys(_PRIVATE_KEYS)
        private = PrivateRuleConfig(
            enabled=private_checker.boolean("enabled", default=True),
            allow_same_top_level=private_checker.boolean("allow_same_top_level"),
            allow_type_checking=private_checker.boolean("allow_type_checking"),
            ignore_modules=private_checker.string_list("ignore_modules"),
            severity=private_checker.severity("severity", default="error"),
        )

    declared_deps = DeclaredDepsRuleConfig()
    if (deps_checker := root.optional_table("declared_deps")) is not None:
        deps_checker.no_unknown_keys(_DECLARED_DEPS_KEYS)
        declared_deps = DeclaredDepsRuleConfig(
            enabled=deps_checker.boolean("enabled"),
            pyproject_path=deps_checker.string("pyproject_path", default="pyproject.toml"),
            include_optional_groups=deps_checker.string_list("include_optional_groups"),
            ignore_packages=deps_checker.string_list("ignore_packages"),
            package_aliases=deps_checker.string_table("package_aliases"),
            allow_type_checking=deps_checker.boolean("allow_type_checking", default=True),
            severity=deps_checker.severity("severity", default="warning"),
        )

    return PyBoundConfig(
        source_roots=root.string_list("source_roots"),
        exclude=root.string_list("exclude", default=DEFAULT_EXCLUDES),
        ignore_syntax_errors=root.boolean("ignore_syntax_errors"),
        layers=tuple(layer_rules),
        forbid=tuple(forbid_rules),
        cycles=cycles,
        private=private,
        declared_deps=declared_deps,
        config_path=config_path,
    )
