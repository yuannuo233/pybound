"""Domain foundation layer: a clean module."""

from __future__ import annotations

from pydantic import BaseModel


class Order(BaseModel):
    """Demonstrates a declared third-party dependency (pydantic)."""

    id: str
    quantity: int = 1


def build_order() -> str:
    """Return a stable representation of a default order."""
    order = Order(id="order-1")
    return f"{order.id} x{order.quantity}"
