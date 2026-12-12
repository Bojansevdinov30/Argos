"""Tenders: one Tender in detail, with its Contracts, its cancellations, its Risk Scores and
Risk Indicator results, and the snapshot it was read from."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from api import cancellations, contracts, paths, risk
from api.cancellations import Cancellation, Cancelled
from api.contracts import TenderContracts
from api.database import DatabaseConnection
from api.risk import EvidenceCard, RiskScores
from api.values import amount, utc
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


class Tender(TenderContracts):
    """A Tender, with the Bidders, Awards and Contracts of `TenderContracts`."""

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
    # Whether it is cancelled: whole, if any cancellation is of the whole Tender; some_lots,
    # if they are only of some of its Lots; null if none is.
    cancelled: Cancelled | None
    cancellations: list[Cancellation]  # Oldest first; none for a Tender that goes on
    portal_url: str
    snapshot: Snapshot
    risk_scores: RiskScores  # Per Scheme Family and composite, each with its coverage
    # The Risk Indicator results that count for it, its Lots' and its Contracts', each with
    # its evidence card: by indicator, then in each indicator's order.
    indicator_results: list[EvidenceCard]
    # The results about the Buyer–Supplier pairs its Contracts form (its Buyer with each of
    # its Suppliers). They count for that Buyer and Supplier, never for the Tender.
    pair_results: list[EvidenceCard]


@router.get("/{tender_id}", responses={404: {"description": "No such Tender"}})
def tender_detail(tender_id: str, connection: DatabaseConnection) -> Tender:
    """One Tender: its Buyer, Procedure Type, CPV codes, estimate, dates and Lots, its
    Bidders, Awards and Contracts, its cancellations, its Risk Scores and Risk Indicator
    results with their evidence, a link to its page on e-nabavki and the snapshot it was
    read from."""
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
    of_contracts = contracts.of_tender(connection, key)
    of_cancellations = cancellations.of_tender(connection, key)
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
        estimated_value=amount(row.estimated_value),
        published_at=utc(row.published_at),
        bid_deadline=utc(row.bid_deadline),
        is_divided=row.is_divided,
        has_e_auction=row.has_e_auction,
        is_framework_agreement=row.is_framework_agreement,
        lots=[Lot(number=number, subject=subject) for number, subject in lots],
        cancelled=cancellations.extent(of_cancellations),
        cancellations=of_cancellations,
        portal_url=row.portal_url,
        snapshot=Snapshot(
            fetched_at=row.fetched_at.astimezone(UTC),
            content_hash=row.content_hash,
            entry_hash=row.entry_hash,
        ),
        bidders=of_contracts.bidders,
        bidders_exact_per_lot=of_contracts.bidders_exact_per_lot,
        awards=of_contracts.awards,
        contracts=of_contracts.contracts,
        risk_scores=risk.scores_of(connection, "tender", str(key)),
        indicator_results=risk.results_of_tender(connection, key),
        pair_results=risk.pair_results_of_tender(connection, key),
    )
