"""Command-line argument parser for pybound."""

from __future__ import annotations

import argparse

from pybound import __version__
from pybound.reporters import GRAPH_FORMATS, METRICS_FORMATS, REPORT_FORMATS


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level CLI parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="pybound",
        description="Python module architecture boundary, cycle, and dependency analyzer.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.required = True

    # pybound check
    check_p = subparsers.add_parser(
        "check",
        help="Analyze a project against architecture and dependency rules.",
    )
    check_p.add_argument("path", nargs="?", default=".", help="Project root directory (default: .)")
    check_p.add_argument("-c", "--config", default=None, help="Path to pybound.toml")
    check_p.add_argument(
        "-f",
        "--format",
        choices=REPORT_FORMATS,
        default="text",
        help="Output format (default: text)",
    )
    check_p.add_argument("-o", "--output", default=None, help="Write report to a file instead of stdout")
    check_p.add_argument(
        "--fail-on",
        choices=("error", "warning", "info"),
        default="error",
        help="Minimum severity that causes exit code 1 (default: error)",
    )
    check_p.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    check_p.add_argument("--trace", action="store_true", help="Show per-stage pipeline timing diagnostics")
    check_p.add_argument(
        "--ignore-syntax-errors",
        action="store_true",
        help="Warn instead of failing when a Python file has syntax errors",
    )

    # pybound graph
    graph_p = subparsers.add_parser(
        "graph",
        help="Export the module dependency graph (Mermaid, DOT, or ASCII).",
    )
    graph_p.add_argument("path", nargs="?", default=".", help="Project root directory (default: .)")
    graph_p.add_argument("-c", "--config", default=None, help="Path to pybound.toml")
    graph_p.add_argument(
        "-f",
        "--format",
        choices=GRAPH_FORMATS,
        default="mermaid",
        help="Graph output format (default: mermaid)",
    )
    graph_p.add_argument("-o", "--output", default=None, help="Write graph to a file instead of stdout")
    graph_p.add_argument(
        "--depth",
        type=int,
        default=None,
        help="Collapse modules to package depth N (e.g. 2 -> pkg.sub)",
    )
    graph_p.add_argument(
        "--focus",
        default=None,
        help="Slice subgraph centered around a module or package prefix",
    )
    graph_p.add_argument(
        "--hops",
        type=int,
        default=1,
        help="Upstream/downstream hops when using --focus (default: 1; -1 for unbounded)",
    )
    graph_p.add_argument(
        "--include-external",
        action="store_true",
        help="Include third-party packages as external nodes",
    )
    graph_p.add_argument(
        "--include-stdlib",
        action="store_true",
        help="Include Python standard library modules as external nodes",
    )
    graph_p.add_argument("--trace", action="store_true", help="Print stage timings to stderr")

    # pybound metrics
    metrics_p = subparsers.add_parser(
        "metrics",
        help="Compute module coupling (Ca/Ce) and instability metrics.",
    )
    metrics_p.add_argument("path", nargs="?", default=".", help="Project root directory (default: .)")
    metrics_p.add_argument("-c", "--config", default=None, help="Path to pybound.toml")
    metrics_p.add_argument(
        "-f",
        "--format",
        choices=METRICS_FORMATS,
        default="text",
        help="Output format (default: text)",
    )
    metrics_p.add_argument("-o", "--output", default=None, help="Write metrics to a file instead of stdout")
    metrics_p.add_argument(
        "--sort",
        choices=("module", "ca", "ce", "instability"),
        default="module",
        help="Sort modules by column (default: module)",
    )
    metrics_p.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    metrics_p.add_argument("--trace", action="store_true", help="Print stage timings to stderr")

    # pybound init
    init_p = subparsers.add_parser(
        "init",
        help="Generate a starter pybound.toml tailored to this project.",
    )
    init_p.add_argument("path", nargs="?", default=".", help="Target project directory (default: .)")
    init_p.add_argument("--force", action="store_true", help="Overwrite an existing pybound.toml")

    # pybound doctor
    doctor_p = subparsers.add_parser(
        "doctor",
        help="Validate configuration, source roots, and discovered modules.",
    )
    doctor_p.add_argument("path", nargs="?", default=".", help="Project root directory (default: .)")
    doctor_p.add_argument("-c", "--config", default=None, help="Path to pybound.toml")

    return parser
