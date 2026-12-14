"""Billing service; closes the orders <-> billing cycle."""

from __future__ import annotations

# R003 fires here (together with service/orders.py): billing and orders import
# each other at module level.
from sample_app.service.orders import place_order


def charge(amounts: dict[str, int]) -> str:
    """Charge each order total; calls back into orders to build the summary."""
    totals = "\n".join(f"{key}: {value}" for key, value in amounts.items())
    summary = place_order()
    return f"{summary}\n{totals}"
