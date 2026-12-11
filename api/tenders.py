"""Tenders: one Tender in detail, with the snapshot it was read from."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from api import paths
from api.database import DatabaseConnection
from db.schema import buyer, lot, snapshot, tender

router = APIRouter(prefix=f"{paths.API}/tenders")


class Buyer(BaseModel):
    id: str
    name: str
    address: str | None
    city: str | None


class Lot(BaseModel):
    number: int
    subject: str


class Snapshot(BaseModel):
    """What proves what the portal showed: when it was fetched, and its hashes."""

    fetched_at: datetime
    content_hash: str  # SHA-256 of the raw response, which anyone holding it can check
    entry_hash: str  # The snapshot log's hash for the entry, which places it in the chain


class Tender(BaseModel):
    id: UUID
    notice_number: str
    subject: str
    buyer: Buyer
    procedure_type: str  # The portal's code, e.g. Open
    contract_type: str | None  # Goods, Services or Works
    cpv_codes: list[str]
    estimated_value: float | None  # Denars without VAT; null when the Buyer did not publish it
    published_at: datetime | None
    bid_deadline: datetime | None
    is_divided: bool
    has_e_auction: bool
    is_framework_agreement: bool
    lots: list[Lot]
    portal_url: str
    snapshot: Snapshot


@router.get("/{tender_id}", responses={404: {"description": "No such Tender"}})
def tender_detail(tender_id: str, connection: DatabaseConnection) -> Tender:
    """One Tender: its Buyer, Procedure Type, CPV codes, estimate, dates and Lots, plus a
    link to its page on e-nabavki and the snapshot it was read from."""
    try:
        key = UUID(tender_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="tender_not_found") from None
    row = connection.execute(
        select(
            tender,
            buyer.c.name.label("buyer_name"),
            buyer.c.address.label("buyer_address"),
            buyer.c.city.label("buyer_city"),
            snapshot.c.fetched_at,
            snapshot.c.content_hash,
            snapshot.c.entry_hash,
        )
        .join(buyer, buyer.c.id == tender.c.buyer_id)
        .join(snapshot, snapshot.c.id == tender.c.snapshot_id)
        .where(tender.c.id == key)
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="tender_not_found")
    lots = connection.execute(
        select(lot.c.number, lot.c.subject).where(lot.c.tender_id == key).order_by(lot.c.number)
    )
    return Tender(
        id=row.id,
        notice_number=row.notice_number,
        subject=row.subject,
        buyer=Buyer(
            id=row.buyer_id, name=row.buyer_name, address=row.buyer_address, city=row.buyer_city
        ),
        procedure_type=row.procedure_type,
        contract_type=row.contract_type,
        cpv_codes=row.cpv_codes,
        estimated_value=float(row.estimated_value) if row.estimated_value is not None else None,
        published_at=_utc(row.published_at),
        bid_deadline=_utc(row.bid_deadline),
        is_divided=row.is_divided,
        has_e_auction=row.has_e_auction,
        is_framework_agreement=row.is_framework_agreement,
        lots=[Lot(number=number, subject=subject) for number, subject in lots],
        portal_url=row.portal_url,
        snapshot=Snapshot(
            fetched_at=row.fetched_at.astimezone(UTC),
            content_hash=row.content_hash,
            entry_hash=row.entry_hash,
        ),
    )


def _utc(moment: datetime | None) -> datetime | None:
    """In UTC, whatever time zone the database session reads it in."""
    return moment.astimezone(UTC) if moment is not None else None
