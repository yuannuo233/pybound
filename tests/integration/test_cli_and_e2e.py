"""End-to-end integration tests covering all CLI subcommands and exit codes."""

from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import unittest

from pybound.cli import main

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_APP = REPO_ROOT / "examples" / "sample_app"


def _run_cli(*argv: str) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    code = main(argv, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class CliEndToEndTests(unittest.TestCase):
    def test_check_sample_app_text_json_and_sarif(self) -> None:
        code, stdout, stderr = _run_cli("check", str(SAMPLE_APP), "--no-color")
        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertNotIn("\x1b[", stdout)
        self.assertIn("[R001]", stdout)
        self.assertIn("[R003]", stdout)
        self.assertIn("[R004]", stdout)
        self.assertIn("[R005]", stdout)
        self.assertIn("suppressed:", stdout)
        self.assertIn("== FAIL ==", stdout)

        # JSON output stays clean on stdout even with --trace (trace goes to stderr).
        code_j, out_j, err_j = _run_cli("check", str(SAMPLE_APP), "--format", "json", "--trace")
        self.assertEqual(code_j, 1)
        payload = json.loads(out_j)
        rule_ids = {v["rule_id"] for v in payload["violations"]}
        self.assertEqual(rule_ids, {"R001", "R003", "R004", "R005"})
        self.assertEqual(payload["counts"]["suppressed"], 1)
        self.assertIn("[trace] discover", err_j)

        # SARIF v2.1.0 output validates structurally and puts hint under result.properties.
        code_s, out_s, _ = _run_cli("check", str(SAMPLE_APP), "--format", "sarif")
        self.assertEqual(code_s, 1)
        sarif = json.loads(out_s)
        self.assertEqual(sarif["version"], "2.1.0")
        results = sarif["runs"][0]["results"]
        self.assertEqual(len(results), 4)
        for item in results:
            self.assertNotIn("properties", item["message"])
            self.assertIn("properties", item)

    def test_graph_metrics_output_file_and_sorting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "nested" / "graph.mmd"
            code, stdout, stderr = _run_cli(
                "graph",
                str(SAMPLE_APP),
                "--format",
                "mermaid",
                "--depth",
                "2",
                "--include-external",
                "--output",
                str(out_file),
            )
            self.assertEqual(code, 0)
            self.assertEqual(stdout, "")
            self.assertEqual(stderr, "")
            graph_text = out_file.read_text(encoding="utf-8")
            self.assertTrue(graph_text.startswith("graph TD"))
            self.assertIn("sample_app.api", graph_text)
            self.assertIn("requests", graph_text)

            code_m, out_m, _ = _run_cli(
                "metrics",
                str(SAMPLE_APP),
                "--format",
                "json",
                "--sort",
                "ca",
            )
            self.assertEqual(code_m, 0)
            data = json.loads(out_m)
            cas = [row["ca"] for row in data["metrics"]]
            self.assertEqual(cas, sorted(cas, reverse=True))

    def test_init_and_doctor_workflow_and_error_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "mini"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "app.py").write_text("import json\n", encoding="utf-8")

            code_init, out_init, _ = _run_cli("init", str(root))
            self.assertEqual(code_init, 0)
            self.assertIn("Created configuration template", out_init)

            # Second init without --force fails with exit code 2 and E104.
            code_dup, _, err_dup = _run_cli("init", str(root))
            self.assertEqual(code_dup, 2)
            self.assertIn("[E104]", err_dup)

            code_doc, out_doc, _ = _run_cli("doctor", str(root))
            self.assertEqual(code_doc, 0)
            self.assertIn("Status: OK", out_doc)

            code_chk, out_chk, _ = _run_cli("check", str(root), "--no-color")
            self.assertEqual(code_chk, 0)
            self.assertIn("== PASS ==", out_chk)

            # Non-existent path returns exit code 2 with E201.
            code_bad, _, err_bad = _run_cli("check", str(root / "does_not_exist"))
            self.assertEqual(code_bad, 2)
            self.assertIn("[E201]", err_bad)

    def test_doctor_warns_when_layer_matches_zero_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg = root / "src" / "mini"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (root / "pybound.toml").write_text(
                'source_roots = ["src"]\n'
                '[[layers]]\n'
                'name = "typo"\n'
                'container = "mini"\n'
                'layers = ["ghost_layer"]\n',
                encoding="utf-8",
            )
            code, out, _ = _run_cli("doctor", str(root))
            self.assertEqual(code, 1)
            self.assertIn("matched 0 modules", out)
            self.assertIn("Status: WARN", out)
