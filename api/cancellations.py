"""A Tender's cancellations, as the Tender detail shows them."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Connection, select

from api.values import utc
from db.schema import cancellation


class Cancellation(BaseModel):
    id: UUID
    published_at: datetime | None
    reason_code: int | None  # The portal's code for the reason
    reason: str | None  # In the law's words
    explanation: str | None  # The Buyer's, where it gave one
    cancels_some_lots: bool  # Only some of the Tender's Lots; the portal doesn't say which
    portal_url: str  # The cancellation's page on e-nabavki


# How much of a Tender its cancellations cancel: the whole Tender, or some of its Lots.
Cancelled = Literal["whole", "some_lots"]


def extent(cancellations: list[Cancellation]) -> Cancelled | None:
    """Whether the Tender is cancelled: as a whole if any cancellation is of the whole
    Tender, else in some Lots if any is of some; None while none is."""
    if any(not cancellation.cancels_some_lots for cancellation in cancellations):
        return "whole"
    return "some_lots" if cancellations else None


def of_tender(connection: Connection, tender_id: UUID) -> list[Cancellation]:
    """The Tender's cancellations, oldest first."""
    rows = connection.execute(
        select(cancellation)
        .where(cancellation.c.tender_id == tender_id)
        .order_by(cancellation.c.published_at.asc().nulls_last(), cancellation.c.id)
    )
    return [
        Cancellation(
            id=row.id,
            published_at=utc(row.published_at),
            reason_code=row.reason_code,
            reason=row.reason,
            explanation=row.explanation,
            cancels_some_lots=row.cancels_some_lots,
            portal_url=row.portal_url,
        )
        for row in rows
    ]
