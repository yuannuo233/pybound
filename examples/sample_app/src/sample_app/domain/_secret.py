"""Private helper module that must not be imported across packages."""

from __future__ import annotations

_SECRET = "sample-app-secret"


def secret_helper() -> str:
    return _SECRET
