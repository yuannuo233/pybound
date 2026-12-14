"""Service layer (middle architectural layer)."""

from __future__ import annotations

# R005 fires here: `requests` is not declared in pyproject.toml.
import requests
from sample_app.domain.order import Order

# R003: the other half of the orders <-> billing cycle.
from sample_app.service.billing import charge


def place_order() -> str:
    """Demonstrates a domain import, a service-internal cycle, and an
    undeclared third-party dependency (`requests`)."""
    order = Order(id="order-1")
    request = requests.get("https://example.invalid/orders")
    return charge({order.id: request.status_code})
