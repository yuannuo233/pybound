"""Domain layer module that breaks the layering on purpose."""

from __future__ import annotations

# R001 fires here: the domain layer is the lowest layer and must not import
# the api layer. The inline comment suppresses only the matching R002 rule,
# which shows how targeted suppression works.
from sample_app.api.routes import list_orders  # pybound: ignore[R002]


def render_report() -> str:
    """Demonstrates a layer violation reported as R001."""
    return list_orders()
