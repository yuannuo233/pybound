"""Unit tests for pybound.config (loader, validator, template)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pybound.config import (
    DEFAULT_EXCLUDES,
    load_config,
    render_init_template,
    validate_config,
    write_init_config,
)
from pybound.errors import ConfigError, ErrorCode


class ConfigTests(unittest.TestCase):
    def test_missing_default_config_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp))
            self.assertIsNone(cfg.config_path)
            self.assertEqual(cfg.exclude, DEFAULT_EXCLUDES)
            self.assertTrue(cfg.cycles.enabled)
            self.assertTrue(cfg.private.enabled)
            self.assertFalse(cfg.declared_deps.enabled)

    def test_explicit_missing_config_raises_e101(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ConfigError) as ctx:
                load_config(Path(tmp), Path("missing.toml"))
            self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_NOT_FOUND)

    def test_invalid_toml_raises_e102(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "pybound.toml"
            bad.write_text("[cycles\nenabled = true\n", encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                load_config(Path(tmp))
            self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_PARSE_ERROR)

    def test_unknown_key_gives_did_you_mean_hint(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            validate_config({"cycls": {"enabled": True}})
        self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_VALIDATION_ERROR)
        self.assertEqual(ctx.exception.context["config_key"], "cycls")
        self.assertIn("cycles", ctx.exception.hint or "")

    def test_explicit_empty_exclude_is_preserved(self) -> None:
        cfg = validate_config({"exclude": []})
        self.assertEqual(cfg.exclude, ())

    def test_duplicate_rule_names_rejected(self) -> None:
        data = {
            "layers": [{"name": "dup", "layers": ["a", "b"]}],
            "forbid": [{"name": "dup", "source": "a", "target": "b"}],
        }
        with self.assertRaises(ConfigError) as ctx:
            validate_config(data)
        self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_VALIDATION_ERROR)
        self.assertIn("already used", ctx.exception.message)

    def test_duplicate_layer_entries_rejected(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            validate_config({"layers": [{"name": "l1", "layers": ["api", "api"]}]})
        self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_VALIDATION_ERROR)

    def test_invalid_severity_rejected(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            validate_config({"cycles": {"severity": "fatal"}})
        self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_VALIDATION_ERROR)
        self.assertEqual(ctx.exception.context["config_key"], "cycles.severity")

    def test_init_template_and_write_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "demo_pkg"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")

            rendered = render_init_template(root)
            self.assertIn('source_roots = ["src"]', rendered)
            self.assertIn('container = "demo_pkg"', rendered)

            created = write_init_config(root)
            self.assertTrue(created.is_file())
            loaded = load_config(root)
            self.assertEqual(loaded.source_roots, ("src",))

            with self.assertRaises(ConfigError) as ctx:
                write_init_config(root, force=False)
            self.assertEqual(ctx.exception.code, ErrorCode.CONFIG_INIT_EXISTS)

            overwritten = write_init_config(root, force=True)
            self.assertEqual(overwritten, created)
