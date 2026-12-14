"""Test package bootstrap: adds ``src/`` to ``sys.path`` for zero-setup unittest runs.

Run from repository root without installing or setting PYTHONPATH:

    python -m unittest discover -s tests -t .
"""

from __future__ import annotations

from pathlib import Path
import sys

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
