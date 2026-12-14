"""Subcommand handlers for the pybound CLI."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import TextIO

from pybound.config import write_init_config
from pybound.engine import analyze_project, build_graph_view, diagnose_project
from pybound.errors import ErrorCode, OutputError
from pybound.models import ModuleMetrics, Severity
from pybound.reporters import render_graph, render_metrics, render_report
from pybound.trace import StageTrace, format_trace_lines


def _should_use_color(no_color: bool, output_file: str | None, stream: TextIO) -> bool:
    if no_color or output_file is not None:
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def _emit_output(content: str, output_file: str | None, stream: TextIO) -> None:
    if output_file is None:
        stream.write(content)
        if not content.endswith("\n"):
            stream.write("\n")
        return

    dest = Path(output_file)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content + ("" if content.endswith("\n") else "\n"), encoding="utf-8")
    except OSError as exc:
        raise OutputError(
            f"Failed to write output file: {dest}",
            code=ErrorCode.OUTPUT_WRITE_ERROR,
            stage="report",
            context={"output_file": str(dest), "os_error": exc.strerror or str(exc)},
            hint="Verify the destination path is writable.",
        ) from exc


def _emit_traces_stderr(traces: tuple[StageTrace, ...], err_stream: TextIO) -> None:
    for line in format_trace_lines(traces):
        err_stream.write(line + "\n")


def _sort_metrics(metrics: tuple[ModuleMetrics, ...], sort_key: str) -> tuple[ModuleMetrics, ...]:
    if sort_key == "ca":
        return tuple(sorted(metrics, key=lambda m: (-m.afferent_coupling, m.module)))
    if sort_key == "ce":
        return tuple(sorted(metrics, key=lambda m: (-m.efferent_coupling, m.module)))
    if sort_key == "instability":
        return tuple(sorted(metrics, key=lambda m: (-m.instability, m.module)))
    return tuple(sorted(metrics, key=lambda m: m.module))


def cmd_check(
    args: argparse.Namespace,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    report = analyze_project(
        Path(args.path),
        config_path=Path(args.config) if args.config else None,
        ignore_syntax_errors=True if args.ignore_syntax_errors else None,
    )
    fail_on = Severity(args.fail_on)
    use_color = _should_use_color(args.no_color, args.output, out)
    rendered = render_report(
        report,
        args.format,
        use_color=use_color,
        show_trace=args.trace and args.format == "text",
        fail_on=fail_on,
    )
    _emit_output(rendered, args.output, out)

    if args.trace and args.format != "text":
        _emit_traces_stderr(report.traces, err)

    return 1 if report.has_failures(fail_on=fail_on) else 0


def cmd_graph(
    args: argparse.Namespace,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    graph, cycles, report = build_graph_view(
        Path(args.path),
        config_path=Path(args.config) if args.config else None,
        depth=args.depth,
        focus=args.focus,
        hops=args.hops,
        include_external=args.include_external,
        include_stdlib=args.include_stdlib,
    )
    rendered = render_graph(graph, args.format, cycles=cycles)
    _emit_output(rendered, args.output, out)

    if args.trace:
        _emit_traces_stderr(report.traces, err)
    return 0


def cmd_metrics(
    args: argparse.Namespace,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    report = analyze_project(
        Path(args.path),
        config_path=Path(args.config) if args.config else None,
    )
    ordered = _sort_metrics(report.metrics, args.sort)
    use_color = _should_use_color(args.no_color, args.output, out)
    rendered = render_metrics(ordered, report.summary, args.format, use_color=use_color)
    _emit_output(rendered, args.output, out)

    if args.trace:
        _emit_traces_stderr(report.traces, err)
    return 0


def cmd_init(
    args: argparse.Namespace,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    del err
    target = write_init_config(Path(args.path), force=args.force)
    out.write(f"Created configuration template: {target}\n")
    out.write("Next step: edit pybound.toml and run `pybound check .`.\n")
    return 0


def cmd_doctor(
    args: argparse.Namespace,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    del err
    info = diagnose_project(
        Path(args.path),
        config_path=Path(args.config) if args.config else None,
    )
    lines = [
        f"pybound doctor (v{info.pybound_version}, Python {info.python_version})",
        f"  root_path:     {info.root_path}",
        f"  config_path:   {info.config_path or '(none — using built-in defaults)'}",
        f"  source_roots:  {', '.join(str(p) for p in info.source_roots)}",
        f"  modules found: {info.module_count}",
        f"  top packages:  {', '.join(info.top_level_packages) if info.top_level_packages else '(none)'}",
        "  rules:",
        f"    layers:        {info.layer_rule_count}",
        f"    forbid:        {info.forbid_rule_count}",
        f"    cycles:        {'enabled' if info.cycles_enabled else 'disabled'}",
        f"    private:       {'enabled' if info.private_enabled else 'disabled'}",
        f"    declared_deps: {'enabled' if info.declared_deps_enabled else 'disabled'}",
    ]
    if info.advisories:
        lines.append("  advisories:")
        for note in info.advisories:
            lines.append(f"    - {note}")
        lines.append("Status: WARN (run `pybound check .` to verify rules)")
    else:
        lines.append("Status: OK (configuration is valid; run `pybound check .` to check rules)")
    out.write("\n".join(lines) + "\n")
    return 0 if info.is_healthy else 1
