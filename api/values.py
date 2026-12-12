"""How the API writes values it reads from the database."""

from datetime import UTC, datetime
from decimal import Decimal


def amount(value: Decimal | None) -> float | None:
    """An amount in denars, as a JSON number."""
    return float(value) if value is not None else None


def utc(moment: datetime | None) -> datetime | None:
    """In UTC, whatever time zone the database session reads it in."""
    return moment.astimezone(UTC) if moment is not None else None
