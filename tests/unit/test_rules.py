"""Unit tests for all five built-in architecture rules (R001..R005)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pybound.config import (
    CyclesRuleConfig,
    DeclaredDepsRuleConfig,
    ForbidRuleConfig,
    LayerRuleConfig,
    PrivateRuleConfig,
    PyBoundConfig,
)
from pybound.errors import ErrorCode, RuleError
from pybound.graph import build_dependency_graph, find_cycles
from pybound.models import ImportKind, ImportRef, ImportScope, ModuleInfo
from pybound.rules import (
    CyclesRule,
    DeclaredDepsRule,
    ForbidRule,
    LayersRule,
    PrivateRule,
    RuleContext,
    run_rules,
)


def _ref(
    src: str,
    tgt: str,
    *,
    kind: ImportKind = ImportKind.INTERNAL,
    scope: ImportScope = ImportScope.TOP_LEVEL,
    suppressed: frozenset[str] = frozenset(),
) -> ImportRef:
    return ImportRef(
        source_module=src,
        target_module=tgt,
        raw_target=tgt,
        imported_name=None,
        file_path=Path(f"src/{src.replace('.', '/')}.py"),
        line=5,
        col=0,
        scope=scope,
        kind=kind,
        suppressed_rules=suppressed,
    )


def _mod(name: str, refs: list[ImportRef]) -> ModuleInfo:
    return ModuleInfo(
        name=name,
        file_path=Path(f"src/{name.replace('.', '/')}.py"),
        source_root=Path("src"),
        is_package=False,
        imports=tuple(refs),
    )


class RulesTests(unittest.TestCase):
    def test_r001_layers_strict_scope_and_suppression(self) -> None:
        modules = [
            _mod("app.api.v", [_ref("app.api.v", "app.domain.m")]),  # skips service -> strict violation
            _mod("app.service.s", []),
            _mod(
                "app.domain.m",
                [
                    _ref("app.domain.m", "app.api.v"),  # upward violation
                    _ref("app.domain.m", "app.service.s", scope=ImportScope.TYPE_CHECKING),  # exempted
                    _ref("app.domain.m", "app.service.s", suppressed=frozenset({"r001"})),  # suppressed
                ],
            ),
        ]
        graph = build_dependency_graph(modules)
        cfg = PyBoundConfig(
            layers=(
                LayerRuleConfig(
                    name="main",
                    container="app",
                    layers=("api", "service", "domain"),
                    strict=True,
                    allow_type_checking=True,
                ),
            )
        )
        res = LayersRule().evaluate(RuleContext(Path("."), cfg, graph, ()))
        self.assertEqual(len(res.violations), 2)
        self.assertEqual(res.suppressed_count, 1)
        pairs = {(v.source_module, v.target_module) for v in res.violations}
        self.assertEqual(pairs, {("app.api.v", "app.domain.m"), ("app.domain.m", "app.api.v")})

    def test_r002_forbid_matches_internal_and_third_party(self) -> None:
        modules = [
            _mod(
                "app.domain.order",
                [
                    _ref("app.domain.order", "requests", kind=ImportKind.THIRD_PARTY),
                    _ref("app.domain.order", "httpx", kind=ImportKind.THIRD_PARTY, suppressed=frozenset({"no-http"})),
                ],
            )
        ]
        graph = build_dependency_graph(modules)
        cfg = PyBoundConfig(
            forbid=(
                ForbidRuleConfig(name="no-http", source="app.domain.*", target="requests", reason="No HTTP"),
                ForbidRuleConfig(name="no-http", source="app.domain.*", target="httpx", reason="No HTTP"),
            )
        )
        res = ForbidRule().evaluate(RuleContext(Path("."), cfg, graph, ()))
        self.assertEqual(len(res.violations), 1)
        self.assertEqual(res.violations[0].target_module, "requests")
        self.assertEqual(res.suppressed_count, 1)

    def test_r003_cycles_reports_and_honors_suppression(self) -> None:
        m_a = _mod("a", [_ref("a", "b")])
        m_b = _mod("b", [_ref("b", "a")])
        graph = build_dependency_graph([m_a, m_b])
        cycles = find_cycles(graph)

        cfg = PyBoundConfig(cycles=CyclesRuleConfig(enabled=True))
        res = CyclesRule().evaluate(RuleContext(Path("."), cfg, graph, cycles))
        self.assertEqual(len(res.violations), 1)
        self.assertEqual(res.violations[0].rule_id, "R003")

        # Suppressed edge silences the cycle.
        m_a_sup = _mod("a", [_ref("a", "b", suppressed=frozenset({"r003"}))])
        graph_sup = build_dependency_graph([m_a_sup, m_b])
        cycles_sup = find_cycles(graph_sup)
        res_sup = CyclesRule().evaluate(RuleContext(Path("."), cfg, graph_sup, cycles_sup))
        self.assertEqual(len(res_sup.violations), 0)
        self.assertEqual(res_sup.suppressed_count, 1)

    def test_r004_private_import_boundaries(self) -> None:
        modules = [
            _mod("pkg.a.pub", [_ref("pkg.a.pub", "pkg.a._internal"), _ref("pkg.a.pub", "pkg.b._secret")]),
            _mod("pkg.a._internal", []),
            _mod("pkg.b._secret", []),
            _mod("pkg.b.__main__", []),
            _mod("pkg.c.caller", [_ref("pkg.c.caller", "pkg.b.__main__")]),
        ]
        graph = build_dependency_graph(modules)
        cfg = PyBoundConfig(private=PrivateRuleConfig(enabled=True, allow_same_top_level=False))
        res = PrivateRule().evaluate(RuleContext(Path("."), cfg, graph, ()))
        # Same-package pkg.a -> pkg.a._internal allowed; dunder __main__ allowed; cross-package pkg.a -> pkg.b._secret rejected.
        self.assertEqual(len(res.violations), 1)
        self.assertEqual(res.violations[0].target_module, "pkg.b._secret")

        cfg_same_top = PyBoundConfig(private=PrivateRuleConfig(enabled=True, allow_same_top_level=True))
        res_same_top = PrivateRule().evaluate(RuleContext(Path("."), cfg_same_top, graph, ()))
        self.assertEqual(len(res_same_top.violations), 0)

    def test_r005_declared_deps_aliases_groups_and_missing_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                '[project]\n'
                'name = "my-app"\n'
                'dependencies = ["PyYAML>=6.0", "my_custom_pkg>=1.0"]\n'
                '[project.optional-dependencies]\n'
                'dev = ["pytest>=8.0"]\n'
                '[dependency-groups]\n'
                'lint = ["ruff>=0.4"]\n',
                encoding="utf-8",
            )
            modules = [
                _mod(
                    "my_app.main",
                    [
                        _ref("my_app.main", "yaml", kind=ImportKind.THIRD_PARTY),  # built-in alias -> PyYAML
                        _ref("my_app.main", "custom_mod", kind=ImportKind.THIRD_PARTY),  # user alias -> my-custom-pkg
                        _ref("my_app.main", "pytest", kind=ImportKind.THIRD_PARTY),  # optional-dependencies dev
                        _ref("my_app.main", "ruff", kind=ImportKind.THIRD_PARTY),  # dependency-groups lint
                        _ref("my_app.main", "ignored_pkg", kind=ImportKind.THIRD_PARTY),  # ignore_packages
                        _ref("my_app.main", "requests", kind=ImportKind.THIRD_PARTY),  # undeclared!
                    ],
                )
            ]
            graph = build_dependency_graph(modules)
            cfg = PyBoundConfig(
                declared_deps=DeclaredDepsRuleConfig(
                    enabled=True,
                    include_optional_groups=("dev", "lint"),
                    ignore_packages=("ignored_pkg",),
                    package_aliases={"custom_mod": "my-custom-pkg"},
                )
            )
            res = DeclaredDepsRule().evaluate(RuleContext(root, cfg, graph, ()))
            self.assertEqual(len(res.violations), 1)
            self.assertEqual(res.violations[0].target_module, "requests")

            # Missing pyproject raises RuleError E501.
            bad_cfg = PyBoundConfig(
                declared_deps=DeclaredDepsRuleConfig(enabled=True, pyproject_path="nope.toml")
            )
            with self.assertRaises(RuleError) as ctx:
                DeclaredDepsRule().evaluate(RuleContext(root, bad_cfg, graph, ()))
            self.assertEqual(ctx.exception.code, ErrorCode.RULE_CONFIG_INVALID)

    def test_unexpected_rule_crash_wrapped_as_e502(self) -> None:
        class BrokenRule:
            rule_id = "R999"
            rule_name = "broken"

            def evaluate(self, ctx: RuleContext):
                del ctx
                raise RuntimeError("boom")

        graph = build_dependency_graph([_mod("app.a", [])])
        ctx = RuleContext(Path("."), PyBoundConfig(), graph, ())
        with self.assertRaises(RuleError) as err:
            run_rules(ctx, rules=(BrokenRule(),))
        self.assertEqual(err.exception.code, ErrorCode.RULE_EXECUTION_ERROR)
        self.assertEqual(err.exception.context["rule_id"], "R999")
        self.assertIsInstance(err.exception.__cause__, RuntimeError)

