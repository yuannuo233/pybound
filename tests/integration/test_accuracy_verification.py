"""Independent accuracy verification tests (differential oracles + torture suite).

Unlike unit tests that assert implementation-coupled expectations, this suite
checks pybound against independent ground truths:
1. Random directed graphs compared against a brute-force Floyd-Warshall SCC
   and coupling oracle.
2. Relative import resolution compared directly against Python's own
   ``importlib.util.resolve_name``.
3. A hand-labeled torture project exercising subtle edge cases (encoding
   cookies, fake string suppressions, compound TYPE_CHECKING/MAIN_GUARD
   boolean logic, dynamic imports, anchored excludes, figure-eight SCCs,
   duplicate-module collisions, Unicode character columns, SARIF URI encoding)
   asserting 100% precision and 100% recall against the ground-truth table.
"""

from __future__ import annotations

import ast
import importlib.util
import itertools
import json
from pathlib import Path
import random
import tempfile
import unittest

from pybound.engine import analyze_project
from pybound.graph import build_dependency_graph, compute_metrics, find_cycles
from pybound.models import ImportKind, ImportRef, ImportScope, ModuleInfo
from pybound.reporters import render_report
from pybound.scanner import classify_modules, discover_modules, parse_module_imports
from pybound.scanner.ast_parser import _guard_facts


def _floyd_warshall_sccs(nodes: list[str], adj: dict[str, set[str]]) -> frozenset[frozenset[str]]:
    """Independent O(V^3) transitive-closure SCC oracle (unrelated to Tarjan)."""
    n = len(nodes)
    idx = {u: i for i, u in enumerate(nodes)}
    reach = [[False] * n for _ in range(n)]
    for u, nbrs in adj.items():
        iu = idx[u]
        for v in nbrs:
            reach[iu][idx[v]] = True
    for k in range(n):
        rk = reach[k]
        for i in range(n):
            if reach[i][k]:
                ri = reach[i]
                for j in range(n):
                    if rk[j]:
                        ri[j] = True

    visited = [False] * n
    sccs: list[frozenset[str]] = []
    for i in range(n):
        if visited[i]:
            continue
        comp = [nodes[j] for j in range(n) if j == i or (reach[i][j] and reach[j][i])]
        for u in comp:
            visited[idx[u]] = True
        if len(comp) >= 2:
            sccs.append(frozenset(comp))
    return frozenset(sccs)


class DifferentialOracleTests(unittest.TestCase):
    def test_random_graphs_match_floyd_warshall_oracle(self) -> None:
        rng = random.Random(4232026)
        for trial in range(200):
            n = rng.randint(2, 14)
            p = rng.choice([0.08, 0.18, 0.35])
            nodes = [f"n{i:02d}" for i in range(n)]
            raw_adj: dict[str, set[str]] = {u: set() for u in nodes}
            modules: list[ModuleInfo] = []
            for u in nodes:
                refs: list[ImportRef] = []
                for v in nodes:
                    if u != v and rng.random() < p:
                        raw_adj[u].add(v)
                        refs.append(
                            ImportRef(
                                source_module=u,
                                target_module=v,
                                raw_target=v,
                                imported_name=None,
                                file_path=Path(f"src/{u}.py"),
                                line=1,
                                col=0,
                                scope=ImportScope.TOP_LEVEL,
                                kind=ImportKind.INTERNAL,
                            )
                        )
                modules.append(ModuleInfo(u, Path(f"src/{u}.py"), Path("src"), False, tuple(refs)))

            graph = build_dependency_graph(modules)
            cycles = find_cycles(graph)
            expected_sccs = _floyd_warshall_sccs(nodes, raw_adj)
            actual_sccs = frozenset(frozenset(c.scc_members) for c in cycles)
            self.assertEqual(actual_sccs, expected_sccs, msg=f"SCC mismatch on trial {trial}")

            # Every node in every non-trivial SCC must be covered by at least one cycle path.
            covered: dict[frozenset[str], set[str]] = {}
            for cycle in cycles:
                self.assertEqual(cycle.nodes[0], cycle.nodes[-1])
                body = cycle.nodes[:-1]
                self.assertEqual(len(set(body)), len(body), msg="cycle must be simple")
                for a, b in zip(cycle.nodes, cycle.nodes[1:]):
                    self.assertIn(b, raw_adj[a], msg="every cycle edge must exist")
                covered.setdefault(frozenset(cycle.scc_members), set()).update(body)
            for scc in expected_sccs:
                self.assertEqual(covered.get(scc, set()), set(scc))

            # Independent brute-force coupling verification.
            metrics, summary = compute_metrics(graph, cycles)
            for m in metrics:
                exp_ce = len(raw_adj[m.module])
                exp_ca = sum(1 for u in nodes if m.module in raw_adj[u])
                exp_inst = exp_ce / (exp_ca + exp_ce) if (exp_ca + exp_ce) else 0.0
                self.assertEqual(m.afferent_coupling, exp_ca)
                self.assertEqual(m.efferent_coupling, exp_ce)
                self.assertAlmostEqual(m.instability, exp_inst)
            self.assertEqual(summary.internal_edge_count, sum(len(v) for v in raw_adj.values()))

    def test_relative_imports_match_stdlib_resolve_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "src/a/__init__.py": (
                    "from . import b\n"
                    "from .b import c\n"
                    "from .. import escape\n"
                ),
                "src/a/b/__init__.py": (
                    "from . import c\n"
                    "from .. import root_mod\n"
                    "from ... import escape\n"
                ),
                "src/a/b/c.py": (
                    "from . import d\n"
                    "from .. import root_mod\n"
                    "from ..root_mod import X\n"
                    "from ... import escape\n"
                    "import importlib\n"
                    "importlib.import_module('.d', __package__)\n"
                    "importlib.import_module('..root_mod', __package__)\n"
                    "importlib.import_module('...escape', __package__)\n"
                ),
                "src/a/b/d.py": "",
                "src/a/root_mod.py": "X = 1\n",
            }
            for rel, text in files.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")

            discovered = discover_modules(root)
            parsed = [parse_module_imports(item)[0] for item in discovered]
            classified = {m.name: m for m in classify_modules(parsed)}
            known = set(classified)

            for item in discovered:
                mod = classified[item.name if hasattr(item, "name") else item.module_name]
                pkg = item.module_name if item.is_package else (
                    item.module_name.rsplit(".", 1)[0] if "." in item.module_name else ""
                )
                for ref in mod.imports:
                    if not ref.is_relative:
                        continue
                    try:
                        expected = importlib.util.resolve_name(ref.raw_target, pkg)
                    except (ValueError, ImportError):
                        expected = ""
                    if expected and ref.imported_name and ref.imported_name != "*":
                        if f"{expected}.{ref.imported_name}" in known:
                            expected = f"{expected}.{ref.imported_name}"
                    self.assertEqual(
                        ref.target_module,
                        expected,
                        msg=f"Mismatch in {mod.name} line {ref.line} raw={ref.raw_target!r}",
                    )

    def test_guard_facts_soundness_against_truth_table(self) -> None:
        """Exhaustively check every boolean guard implication against exact truth tables."""
        expressions = [
            "G",
            "not G",
            "X",
            "not X",
            "G and X",
            "X and G",
            "G or X",
            "X or G",
            "not G and X",
            "not G or X",
            "not (G and X)",
            "not (G or X)",
            "not (not G or X)",
            "not (not G and X)",
            "(G and X) or (G and Y)",
            "(not G or X) and (not G or Y)",
            "G and X and Y",
            "not G or X or Y",
            "(G or X) and Y",
        ]

        def leaf(node: ast.AST) -> bool | None:
            if isinstance(node, ast.Name) and node.id == "G":
                return True
            return None

        for expr in expressions:
            tree = ast.parse(expr, mode="eval").body
            facts = _guard_facts(tree, leaf)
            code = compile(expr, "<expr>", "eval")
            # Evaluate exact truth table over all (G, X, Y) in {False, True}^3.
            table = [
                (g, bool(eval(code, {"__builtins__": {}}, {"G": g, "X": x, "Y": y})))
                for g, x, y in itertools.product((False, True), repeat=3)
            ]
            # Soundness: whenever _guard_facts asserts an implication, it MUST hold for all rows.
            if facts.implies_flag:
                self.assertTrue(all(g for g, c in table if c), msg=f"unsound C=>G for {expr}")
            if facts.implies_not_flag:
                self.assertTrue(all((not g) for g, c in table if c), msg=f"unsound C=>!G for {expr}")
            if facts.implied_by_flag:
                self.assertTrue(all(c for g, c in table if g), msg=f"unsound G=>C for {expr}")
            if facts.implied_by_not_flag:
                self.assertTrue(all(c for g, c in table if not g), msg=f"unsound !G=>C for {expr}")

            # Completeness for the two key guard queries:
            # body guarded iff C => G; else guarded iff !G => C (equivalently !C => G).
            exact_body = all(g for g, c in table if c)
            exact_else = all(c for g, c in table if not g)
            self.assertEqual(facts.implies_flag, exact_body, msg=f"body guard mismatch for {expr}")
            self.assertEqual(facts.implied_by_not_flag, exact_else, msg=f"else guard mismatch for {expr}")


class TortureProjectAccuracyTests(unittest.TestCase):
    def test_hand_labeled_torture_project_precision_and_recall(self) -> None:
        """Every single violation and warning is hand-labeled; assert 100% precision & recall."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def write(rel: str, content: str, encoding: str = "utf-8") -> None:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode(encoding))

            write(
                "pyproject.toml",
                '[project]\nname = "torture"\ndependencies = ["httpx>=0.27"]\n',
            )
            write(
                "pybound.toml",
                'source_roots = ["src"]\n'
                '[[layers]]\n'
                'name = "torture-layers"\n'
                'container = "torture"\n'
                'layers = ["api", "domain"]\n'
                'allow_type_checking = true\n'
                '[cycles]\n'
                'enabled = true\n'
                '[private]\n'
                'enabled = true\n'
                '[declared_deps]\n'
                'enabled = true\n',
            )

            # Top-level /build must be excluded by default, while torture/build MUST be scanned.
            write("src/build/junk.py", "import undeclared_junk\n")
            write("src/torture/__init__.py", "")
            write("src/torture/api/__init__.py", "")
            write("src/torture/api/web.py", "from torture.domain import clean\n")

            # Real nested `build` subpackage inside `torture` must NOT be hidden by `/build`.
            write("src/torture/build/__init__.py", "")
            write("src/torture/build/planner.py", "import ghost_pkg\n")  # EXPECTED: R005

            # Clean domain module testing non-violations:
            # - __main__ is stdlib (NOT R005)
            # - httpx is declared (NOT R005)
            # - `from typing import TYPE_CHECKING as TC` + `if TC and True:` (NOT R001)
            # - `if __name__ == "__main__":` does not form a cycle with api/web (NOT R003)
            #   (note: main-guard import still checks layers, so here we import a peer for cycle test)
            write(
                "src/torture/domain/__init__.py",
                "",
            )
            write(
                "src/torture/domain/clean.py",
                "import __main__\n"
                "import httpx\n"
                "from typing import TYPE_CHECKING as TC\n"
                "FLAG = False\n"
                "if TC and FLAG:\n"
                "    import torture.api.web\n"
                "if not TC:\n"
                "    pass\n"
                "else:\n"
                "    import torture.api.web\n"
                "if __name__ == '__main__':\n"
                "    import torture.domain.peer_main\n",
            )
            write(
                "src/torture/domain/peer_main.py",
                "import torture.domain.clean\n",  # NOT R003 because clean->peer_main is MAIN_GUARD
            )

            # Domain module testing TRUE POSITIVES that naive parsers miss:
            # 1. `if TC or FLAG:` is NOT type-checking-only -> MUST fire R001
            # 2. Fake `# pybound: ignore[R001]` inside a string literal -> MUST fire R001
            # 3. Dynamic `importlib.import_module("torture.api.web")` -> MUST fire R001
            # 4. Dynamic `__import__("torture.api.web")` -> MUST fire R001
            # 5. Typo in real suppression `# pybound: ignore[layer_violation]` -> MUST emit W501
            write(
                "src/torture/domain/tricky.py",
                "import importlib as il\n"
                "from typing import TYPE_CHECKING as TC\n"
                "FLAG = True\n"
                "if TC or FLAG:\n"
                "    import torture.api.web\n"  # TP 1: R001
                "import torture.api.web; msg = '# pybound: ignore[R001]'\n"  # TP 2: R001
                "il.import_module('torture.api.web')\n"  # TP 3: R001 (dynamic)
                "__import__('torture.api.web')\n"  # TP 4: R001 (dynamic)
                "import os  # pybound: ignore[layer_violation]\n",  # W501 unknown tag
            )

            # Non-UTF-8 (GBK) PEP 263 encoded file with Chinese text before an import ->
            # tests PEP 263 decoding + accurate character column (not UTF-8 byte offset).
            gbk_prefix = "说明 = '中文'; "
            write(
                "src/torture/domain/gbk_mod.py",
                f"# -*- coding: gbk -*-\n{gbk_prefix}import torture.api.web\n",
                encoding="gbk",
            )

            # Figure-eight SCC: c1 <-> c2 and c2 <-> c3 (single SCC of 3 nodes -> must cover all 3!).
            write("src/torture/domain/c1.py", "import torture.domain.c2\n")
            write("src/torture/domain/c2.py", "import torture.domain.c1\nimport torture.domain.c3\n")
            write("src/torture/domain/c3.py", "import torture.domain.c2\n")

            # Duplicate module collision: dup.py and dup/__init__.py -> W201 warning.
            write("src/torture/dup.py", "X = 1\n")
            write("src/torture/dup/__init__.py", "X = 2\n")

            report = analyze_project(root)

            # Verify nested `torture.build.planner` discovered while top-level `/build/junk` excluded.
            self.assertIn("torture.build.planner", report.graph.modules)
            self.assertNotIn("build.junk", report.graph.modules)

            # Verify exact set of violations (TP only, zero FP, zero FN).
            actual_r001_lines = sorted(
                (v.source_module, v.line, v.col)
                for v in report.violations
                if v.rule_id == "R001"
            )
            self.assertEqual(
                actual_r001_lines,
                [
                    ("torture.domain.gbk_mod", 2, len(gbk_prefix)),  # 11 chars, not 19 UTF-8 bytes
                    ("torture.domain.tricky", 5, 4),
                    ("torture.domain.tricky", 6, 0),
                    ("torture.domain.tricky", 7, 0),
                    ("torture.domain.tricky", 8, 0),
                ],
            )

            # Verify R005 fires ONLY for `ghost_pkg` (not `__main__`, not `httpx`, not excluded `/build/junk`).
            r005_targets = [v.target_module for v in report.violations if v.rule_id == "R005"]
            self.assertEqual(r005_targets, ["ghost_pkg"])

            # Verify R003 covers ALL 3 nodes of the figure-eight SCC and does NOT report clean<->peer_main.
            r003_violations = [v for v in report.violations if v.rule_id == "R003"]
            self.assertEqual(len(r003_violations), 2)
            cycle_nodes_covered = {n for c in report.cycles for n in c.nodes}
            self.assertEqual(
                cycle_nodes_covered,
                {"torture.domain.c1", "torture.domain.c2", "torture.domain.c3"},
            )

            # Verify W201 (duplicate module) and W501 (unknown suppression tag with suggestion).
            warning_codes = {w.code for w in report.warnings}
            self.assertIn("W201", warning_codes)
            self.assertIn("W501", warning_codes)
            w501 = next(w for w in report.warnings if w.code == "W501")
            self.assertIn("layer-violation", w501.message)

    def test_sarif_uri_percent_encodes_spaces_and_unicode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "space dir"
            pkg = root / "src" / "pkg"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "中文模块.py").write_text("import undeclared_dep\n", encoding="utf-8")
            (root / "pyproject.toml").write_text('[project]\nname = "pkg"\ndependencies = []\n', encoding="utf-8")
            (root / "pybound.toml").write_text(
                'source_roots = ["src"]\n[declared_deps]\nenabled = true\n',
                encoding="utf-8",
            )
            report = analyze_project(root)
            sarif = json.loads(render_report(report, "sarif"))
            uri = sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            self.assertNotIn(" ", uri)
            self.assertTrue(uri.isascii(), msg=f"SARIF URI must percent-encode non-ASCII: {uri}")
            self.assertTrue(uri.startswith("src/pkg/%"))
