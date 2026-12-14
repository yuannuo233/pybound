"""Lightweight pipeline stage tracing for transparent troubleshooting."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import time
from typing import Any, Iterator


@dataclass(frozen=True)
class StageTrace:
    """Timing and counter record for one completed pipeline stage."""

    stage: str
    duration_ms: float
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "duration_ms": round(self.duration_ms, 3),
            "details": dict(self.details),
        }


def format_trace_lines(records: tuple[StageTrace, ...] | list[StageTrace]) -> list[str]:
    """Render stage trace records as aligned terminal lines."""
    lines: list[str] = []
    for rec in records:
        detail_str = ""
        if rec.details:
            pairs = ", ".join(f"{k}={v}" for k, v in rec.details.items())
            detail_str = f" | {pairs}"
        lines.append(f"[trace] {rec.stage:<12} {rec.duration_ms:7.2f} ms{detail_str}")
    return lines


class DiagnosticTracer:
    """Collects per-stage timings and structured key-value metrics.

    Recording is always on (it costs microseconds per stage); the CLI decides
    whether to display the records via ``--trace``.
    """

    def __init__(self) -> None:
        self._records: list[StageTrace] = []

    @property
    def records(self) -> tuple[StageTrace, ...]:
        return tuple(self._records)

    @contextmanager
    def stage(self, name: str) -> Iterator[dict[str, Any]]:
        """Time a pipeline stage and let the caller attach counter details."""
        details: dict[str, Any] = {}
        start = time.perf_counter()
        try:
            yield details
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._records.append(StageTrace(stage=name, duration_ms=elapsed_ms, details=details))

    def format_lines(self) -> list[str]:
        """Format recorded stage traces for terminal output."""
        return format_trace_lines(self._records)
