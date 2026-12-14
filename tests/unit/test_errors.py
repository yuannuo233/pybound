"""Unit tests for pybound.errors and pybound.trace."""

from __future__ import annotations

import unittest

from pybound.errors import ConfigError, ErrorCode, PyBoundError
from pybound.trace import DiagnosticTracer, format_trace_lines


class ErrorAndTraceTests(unittest.TestCase):
    def test_error_format_diagnostic_includes_code_stage_context_hint(self) -> None:
        err = ConfigError(
            "Bad config option",
            code=ErrorCode.CONFIG_VALIDATION_ERROR,
            context={"config_key": "cycles.enabled", "value": "'yes'"},
            hint="Use true or false.",
        )
        text = err.format_diagnostic()
        self.assertIn("[E103] (config) Bad config option", text)
        self.assertIn("config_key='cycles.enabled'", text)
        self.assertIn("hint: Use true or false.", text)

    def test_default_error_metadata(self) -> None:
        err = PyBoundError("generic")
        self.assertEqual(err.code, ErrorCode.CONFIG_VALIDATION_ERROR)
        self.assertEqual(err.stage, "unknown")
        self.assertNotIn("hint:", err.format_diagnostic())

    def test_tracer_records_stage_and_formats_lines(self) -> None:
        tracer = DiagnosticTracer()
        with tracer.stage("discover") as details:
            details["files"] = 12
        with tracer.stage("graph") as details:
            details["nodes"] = 10
            details["edges"] = 15

        self.assertEqual(len(tracer.records), 2)
        self.assertEqual(tracer.records[0].stage, "discover")
        self.assertEqual(tracer.records[0].details["files"], 12)
        self.assertGreaterEqual(tracer.records[0].duration_ms, 0.0)

        lines = format_trace_lines(tracer.records)
        self.assertEqual(len(lines), 2)
        self.assertIn("[trace] discover", lines[0])
        self.assertIn("files=12", lines[0])
        self.assertEqual(lines, tracer.format_lines())
