"""Locate, parse and validate ``pybound.toml``.

Configuration lives in exactly one place: ``<project>/pybound.toml``. When the
file is absent the built-in defaults from :mod:`pybound.config.schema` apply.
"""

from __future__ import annotations

import logging
from pathlib import Path
import tomllib
from typing import Any

from pybound.config.schema import PyBoundConfig
from pybound.config.validator import validate_config
from pybound.errors import ConfigError, ErrorCode

log = logging.getLogger(__name__)

CONFIG_FILENAME = "pybound.toml"


def discover_config_path(root_path: Path, explicit_path: Path | None = None) -> Path | None:
    """Return the configuration file to use, or ``None`` for built-in defaults.

    A relative ``explicit_path`` is resolved against ``root_path``.
    """
    if explicit_path is None:
        candidate = root_path / CONFIG_FILENAME
        return candidate if candidate.is_file() else None

    resolved = explicit_path if explicit_path.is_absolute() else root_path / explicit_path
    if not resolved.is_file():
        raise ConfigError(
            f"Configuration file not found: {resolved}",
            code=ErrorCode.CONFIG_NOT_FOUND,
            stage="config",
            context={"path": str(resolved), "root_path": str(root_path)},
            hint="Relative --config paths are resolved against the project path. "
            "Run 'pybound init' to create a pybound.toml.",
        )
    return resolved


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ConfigError(
            f"Could not read configuration file: {path}",
            code=ErrorCode.CONFIG_IO_ERROR,
            stage="config",
            context={"path": str(path), "os_error": exc.strerror or str(exc)},
            hint="Check that the file exists and is readable.",
        ) from exc

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ConfigError(
            f"Configuration file is not valid UTF-8: {path}",
            code=ErrorCode.CONFIG_PARSE_ERROR,
            stage="config",
            context={"path": str(path), "byte_offset": exc.start},
            hint="Save pybound.toml as UTF-8.",
        ) from exc

    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            f"Invalid TOML in {path}: {exc}",
            code=ErrorCode.CONFIG_PARSE_ERROR,
            stage="config",
            context={"path": str(path), "line": getattr(exc, "lineno", None), "col": getattr(exc, "colno", None)},
            hint="Fix the TOML syntax at the reported position (a missing quote or bracket is the usual cause).",
        ) from exc


def load_config(root_path: Path, config_path: Path | None = None) -> PyBoundConfig:
    """Load configuration for ``root_path``, or return defaults when no file exists.

    Raises :class:`~pybound.errors.ConfigError` with codes ``E101`` (missing
    explicit file), ``E102`` (bad TOML) or ``E103`` (invalid value).
    """
    resolved_root = Path(root_path)
    path = discover_config_path(resolved_root, config_path)
    if path is None:
        log.debug("no %s in %s; using built-in defaults", CONFIG_FILENAME, resolved_root)
        return PyBoundConfig()

    config = validate_config(_read_toml(path), config_path=path)
    log.debug(
        "loaded %s: %d layer rule(s), %d forbid rule(s)",
        path,
        len(config.layers),
        len(config.forbid),
    )
    return config
