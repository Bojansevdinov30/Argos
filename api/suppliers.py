"""Suppliers: one Supplier or Bidder in detail, with the Awards it won, its Risk Scores
and the Risk Indicator results about its Buyer–Supplier pairs.

A party that could be a natural person (keyed `x-` or `n-`, and not a Sole Trader) gets no
Risk Score and no pair result (ADR-0001): its `risk_scores` is null."""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from api import paths, risk
from api.contracts import BuyerRef
from api.database import DatabaseConnection
from api.risk import EvidenceCard, RiskScores
from api.values import amount, embs, utc
from db.schema import award, buyer, contract, supplier, supplier_alias
from pipeline.catalogue import may_receive_a_risk_score

router = APIRouter(prefix=f"{paths.API}/suppliers")


class AwardedLot(BaseModel):
    number: int
    subject: str


class AwardedContract(BaseModel):
    """The Awards of one Contract the Supplier signed: the Lots, and the Contract itself."""

    contract_id: UUID
    notice_number: str
    tender_id: UUID | None  # Null until Argos has the Tender
    subject: str
    buyer: BuyerRef
    lots: list[AwardedLot]
    signed_on: date | None
    published_at: datetime | None
    value_with_vat: float | None  # Denars
    value_without_vat: float | None  # Denars; for a framework agreement, its ceiling
    is_framework_agreement: bool
    portal_url: str  # The Contract's page on e-nabavki


class Supplier(BaseModel):
    id: str
    embs: str | None  # Null for a party without an ЕМБС, such as a foreign Bidder
    name: str  # The latest spelling
    aliases: list[str]  # Its other spellings
    edb: str | None  # The tax number
    address: str | None
    city: str | None
    is_sole_trader: bool
    is_foreign: bool
    # When a Contract record, Direct Purchase or Contract concluded under a framework
    # agreement naming it was first published
    first_seen: date | None
    awards: list[AwardedContract]  # Newest first
    # Per Scheme Family and composite. Null for a party that may not receive a Risk Score:
    # one that could be a natural person, keyed `x-` or `n-` and not a Sole Trader.
    risk_scores: RiskScores | None
    # The Risk Indicator results about its Buyer–Supplier pairs, with their evidence cards.
    indicator_results: list[EvidenceCard]


@router.get("/{supplier_id}", responses={404: {"description": "No such Supplier or Bidder"}})
def supplier_detail(supplier_id: str, connection: DatabaseConnection) -> Supplier:
    """One Supplier or Bidder: its ЕМБС, names, details and the Awards it won, its Risk
    Scores and its pairs' Risk Indicator results with their evidence."""
    row = connection.execute(select(supplier).where(supplier.c.id == supplier_id)).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="supplier_not_found")
    aliases = connection.execute(
        select(supplier_alias.c.name)
        .where(supplier_alias.c.supplier_id == row.id, supplier_alias.c.name != row.name)
        .order_by(supplier_alias.c.name)
    ).scalars()
    may_receive = may_receive_a_risk_score(row.id, row.is_sole_trader)
    return Supplier(
        id=row.id,
        embs=embs(row.id),
        name=row.name,
        aliases=list(aliases),
        edb=row.edb,
        address=row.address,
        city=row.city,
        is_sole_trader=row.is_sole_trader,
        is_foreign=row.is_foreign,
        first_seen=row.first_seen,
        awards=_awards(connection, row.id),
        risk_scores=risk.scores_of(connection, "supplier", row.id) if may_receive else None,
        indicator_results=risk.results_of_supplier(connection, row.id) if may_receive else [],
    )


def _awards(connection: DatabaseConnection, supplier_id: str) -> list[AwardedContract]:
    contracts = connection.execute(
        select(contract, buyer.c.name.label("buyer_name"))
        .join(buyer, buyer.c.id == contract.c.buyer_id)
        .where(contract.c.supplier_id == supplier_id)
        .order_by(
            contract.c.signed_on.desc().nulls_last(),
            contract.c.published_at.desc().nulls_last(),
            contract.c.id,
        )
    ).all()
    lots = connection.execute(
        select(award.c.contract_id, award.c.lot_number, award.c.subject)
        .where(award.c.contract_id.in_([row.id for row in contracts]))
        .order_by(award.c.lot_number)
    ).all()
    return [
        AwardedContract(
            contract_id=row.id,
            notice_number=row.notice_number,
            tender_id=row.tender_id,
            subject=row.subject,
            buyer=BuyerRef(id=row.buyer_id, name=row.buyer_name),
            lots=[
                AwardedLot(number=lot.lot_number, subject=lot.subject)
                for lot in lots
                if lot.contract_id == row.id
            ],
            signed_on=row.signed_on,
            published_at=utc(row.published_at),
            value_with_vat=amount(row.value_with_vat),
            value_without_vat=amount(row.value_without_vat),
            is_framework_agreement=row.is_framework_agreement,
            portal_url=row.portal_url,
        )
        for row in contracts
    ]
