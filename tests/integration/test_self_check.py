"""Dogfooding integration test: pybound enforces its own architecture boundaries."""

from __future__ import annotations

from pathlib import Path
import unittest

from pybound.engine import analyze_project, diagnose_project

REPO_ROOT = Path(__file__).resolve().parents[2]


class SelfArchitectureTests(unittest.TestCase):
    def test_pybound_passes_its_own_rules(self) -> None:
        report = analyze_project(REPO_ROOT)
        self.assertEqual(
            report.violations,
            (),
            msg="\n".join(f"[{v.rule_id}] {v.file_path}:{v.line} {v.message}" for v in report.violations),
        )
        self.assertEqual(report.cycles, ())
        self.assertEqual(report.summary.external_dependency_count, 0)
        self.assertGreaterEqual(report.summary.module_count, 25)

    def test_pybound_doctor_reports_no_advisories(self) -> None:
        info = diagnose_project(REPO_ROOT)
        self.assertTrue(info.is_healthy, msg=f"Unexpected advisories: {info.advisories}")
        self.assertEqual(info.top_level_packages, ("pybound",))
