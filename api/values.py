"""How the API writes values it reads from the database."""

import re
from datetime import UTC, datetime
from decimal import Decimal

from pipeline.parties import EMBS_PATTERN

_EMBS = re.compile(EMBS_PATTERN)


def amount(value: Decimal | None) -> float | None:
    """An amount in denars, as a JSON number."""
    return float(value) if value is not None else None


def embs(supplier_id: str) -> str | None:
    """A Supplier's ЕМБС: its id, when that is one (db/schema.py: supplier.id)."""
    return supplier_id if _EMBS.fullmatch(supplier_id) else None


def utc(moment: datetime | None) -> datetime | None:
    """In UTC, whatever time zone the database session reads it in."""
    return moment.astimezone(UTC) if moment is not None else None
