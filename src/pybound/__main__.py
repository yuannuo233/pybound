"""Allow running pybound via ``python -m pybound``."""

from __future__ import annotations

from pybound.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
