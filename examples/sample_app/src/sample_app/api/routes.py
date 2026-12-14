"""Routing layer (highest architectural layer)."""

from __future__ import annotations

# api -> service is an allowed downward dependency.
from sample_app.service.orders import place_order

# R004 fires here: `_secret` is private to the domain package.
from sample_app.domain._secret import secret_helper


def list_orders() -> str:
    """Demonstrates an allowed service import plus a private-module import."""
    return place_order() + secret_helper()
