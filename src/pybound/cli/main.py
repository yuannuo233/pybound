"""Main CLI entry point and structured exit code handling."""

from __future__ import annotations

import logging
import sys
import traceback
from typing import Sequence, TextIO

from pybound.cli.commands import cmd_check, cmd_doctor, cmd_graph, cmd_init, cmd_metrics
from pybound.cli.parser import build_parser
from pybound.errors import PyBoundError

_DISPATCH = {
    "check": cmd_check,
    "graph": cmd_graph,
    "metrics": cmd_metrics,
    "init": cmd_init,
    "doctor": cmd_doctor,
}


def _relax_encoding(stream: TextIO) -> None:
    """Never crash on characters the terminal cannot display (e.g. emoji in paths)."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(errors="backslashreplace")
    except (ValueError, OSError):  # closed or detached stream
        pass


def main(
    argv: Sequence[str] | None = None,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Execute the pybound CLI and return a POSIX exit code.

    Exit codes:
      0   Success (check passed or non-check command completed)
      1   Check failed (violations met --fail-on threshold)
      2   Predictable configuration, I/O, or argument error (PyBoundError)
      3   Unexpected internal error
      130 Interrupted by keyboard (Ctrl-C)
    """
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr
    _relax_encoding(stdout)
    _relax_encoding(stderr)
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    handler = _DISPATCH[args.command]

    trace_enabled = bool(getattr(args, "trace", False))
    pkg_logger = logging.getLogger("pybound")
    debug_handler: logging.StreamHandler[TextIO] | None = None
    previous_level = pkg_logger.level
    if trace_enabled:
        debug_handler = logging.StreamHandler(stderr)
        debug_handler.setFormatter(logging.Formatter("[debug] %(name)s: %(message)s"))
        pkg_logger.addHandler(debug_handler)
        pkg_logger.setLevel(logging.DEBUG)

    try:
        return handler(args, out=stdout, err=stderr)
    except PyBoundError as exc:
        if trace_enabled:
            # Includes the original cause (``raise ... from``) for root-cause analysis.
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=stderr)
        stderr.write(exc.format_diagnostic() + "\n")
        return 2
    except KeyboardInterrupt:
        stderr.write("Interrupted.\n")
        return 130
    except Exception as exc:  # pragma: no cover - defensive catch for unexpected bugs
        stderr.write(f"[INTERNAL] Unexpected {type(exc).__name__}: {exc}\n")
        if trace_enabled:
            stderr.write(traceback.format_exc())
        else:
            stderr.write("Re-run with --trace for a full traceback.\n")
        return 3
    finally:
        if debug_handler is not None:
            pkg_logger.removeHandler(debug_handler)
            pkg_logger.setLevel(previous_level)


if __name__ == "__main__":
    raise SystemExit(main())
