"""Unit tests for pybound.scanner (discovery, AST parser, classifier)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pybound.errors import DiscoveryError, ErrorCode, ParseError
from pybound.models import ImportKind, ImportScope
from pybound.scanner import (
    classify_modules,
    discover_modules,
    parse_module_imports,
    resolve_source_roots,
)


def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class ScannerTests(unittest.TestCase):
    def test_discovery_auto_detects_src_layout_and_applies_posix_excludes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_files(
                root,
                {
                    "src/pkg/__init__.py": "",
                    "src/pkg/core.py": "x = 1\n",
                    "src/pkg/generated/skip_me.py": "x = 2\n",
                    "scripts/outside.py": "x = 3\n",
                },
            )
            roots = resolve_source_roots(root)
            self.assertEqual(roots, [root / "src"])

            discovered = discover_modules(root, exclude=("pkg/generated",))
            names = [item.module_name for item in discovered]
            self.assertEqual(names, ["pkg", "pkg.core"])

    def test_discovery_rejects_file_as_target_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            single_file = Path(tmp) / "hello.py"
            single_file.write_text("x = 1\n", encoding="utf-8")
            with self.assertRaises(DiscoveryError) as ctx:
                resolve_source_roots(single_file)
            self.assertEqual(ctx.exception.code, ErrorCode.TARGET_NOT_FOUND)

    def test_ast_parser_relative_imports_and_out_of_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_files(
                root,
                {
                    "src/pkg/__init__.py": "from . import sub\nfrom .. import escaped\n",
                    "src/pkg/sub/__init__.py": "from .. import helper\n",
                    "src/pkg/sub/mod.py": "from . import leaf\nfrom ..helper import fn\nfrom ...too_far import x\n",
                    "src/pkg/sub/leaf.py": "",
                    "src/pkg/helper.py": "def fn(): pass\n",
                },
            )
            discovered = discover_modules(root)
            parsed = [parse_module_imports(item)[0] for item in discovered]
            classified = {m.name: m for m in classify_modules(parsed)}

            pkg_imports = classified["pkg"].imports
            self.assertEqual(pkg_imports[0].target_module, "pkg.sub")
            self.assertEqual(pkg_imports[0].kind, ImportKind.INTERNAL)
            # `from .. import escaped` inside top-level package `pkg` is out of bounds.
            self.assertEqual(pkg_imports[1].target_module, "")
            self.assertEqual(pkg_imports[1].kind, ImportKind.UNRESOLVED)

            sub_init = classified["pkg.sub"].imports
            self.assertEqual(sub_init[0].target_module, "pkg.helper")
            self.assertEqual(sub_init[0].kind, ImportKind.INTERNAL)

            mod_imports = classified["pkg.sub.mod"].imports
            self.assertEqual(mod_imports[0].target_module, "pkg.sub.leaf")
            self.assertEqual(mod_imports[1].target_module, "pkg.helper")
            self.assertEqual(mod_imports[2].target_module, "")
            self.assertEqual(mod_imports[2].kind, ImportKind.UNRESOLVED)

    def test_ast_parser_scopes_and_suppressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code = (
                "from __future__ import annotations\n"
                "from typing import TYPE_CHECKING\n"
                "import os  # pybound: ignore[R002, custom-rule]\n"
                "if TYPE_CHECKING:\n"
                "    import json\n"
                "else:\n"
                "    import math\n"
                "if not TYPE_CHECKING:\n"
                "    import re\n"
                "else:\n"
                "    import pathlib\n"
                "def load():\n"
                "    import requests  # pybound: ignore\n"
            )
            _write_files(root, {"src/demo/app.py": code})
            discovered = discover_modules(root)
            mod, warnings = parse_module_imports(discovered[0])
            self.assertEqual(warnings, [])
            classified = classify_modules([mod])[0]
            by_target = {ref.target_module: ref for ref in classified.imports}

            self.assertEqual(by_target["os"].scope, ImportScope.TOP_LEVEL)
            self.assertEqual(by_target["os"].kind, ImportKind.STDLIB)
            self.assertEqual(by_target["os"].suppressed_rules, frozenset({"r002", "custom-rule"}))

            self.assertEqual(by_target["json"].scope, ImportScope.TYPE_CHECKING)
            self.assertEqual(by_target["math"].scope, ImportScope.TOP_LEVEL)
            self.assertEqual(by_target["re"].scope, ImportScope.TOP_LEVEL)
            self.assertEqual(by_target["pathlib"].scope, ImportScope.TYPE_CHECKING)

            self.assertEqual(by_target["requests"].scope, ImportScope.LAZY)
            self.assertEqual(by_target["requests"].kind, ImportKind.THIRD_PARTY)
            self.assertEqual(by_target["requests"].suppressed_rules, frozenset({"*"}))

    def test_classifier_refines_from_package_import_submodule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_files(
                root,
                {
                    "src/pkg/__init__.py": "from pkg import sub\n",
                    "src/pkg/sub.py": "VALUE = 1\n",
                },
            )
            discovered = discover_modules(root)
            parsed = [parse_module_imports(item)[0] for item in discovered]
            classified = {m.name: m for m in classify_modules(parsed)}
            ref = classified["pkg"].imports[0]
            self.assertEqual(ref.target_module, "pkg.sub")
            self.assertEqual(ref.kind, ImportKind.INTERNAL)

    def test_syntax_error_raises_or_warns_based_on_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_files(root, {"src/broken/bad.py": "def broken(:\n    pass\n"})
            discovered = discover_modules(root)

            with self.assertRaises(ParseError) as ctx:
                parse_module_imports(discovered[0], ignore_syntax_errors=False)
            self.assertEqual(ctx.exception.code, ErrorCode.SYNTAX_PARSE_ERROR)

            mod, warnings = parse_module_imports(discovered[0], ignore_syntax_errors=True)
            self.assertEqual(mod.imports, ())
            self.assertEqual(len(warnings), 1)
            self.assertEqual(warnings[0].line, 1)
