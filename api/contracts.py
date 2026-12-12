"""A Tender's Contracts, with their Awards, Offers and Bidders, and their Annexes and
realization, as the Tender detail shows them."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Connection, Label, Row, select

from api import after_signing
from api.after_signing import Annex, Duration, Realization
from api.values import amount, utc
from db.schema import award, bidder, contract, offer, supplier


class BuyerRef(BaseModel):
    """A Buyer as a Contract or a Tender names it: enough to show it and link to its page."""

    id: str
    name: str


class SupplierRef(BaseModel):
    """A Supplier or Bidder as a Tender names it: enough to show it and link to its page."""

    id: str
    name: str
    is_sole_trader: bool
    is_foreign: bool


class Offer(BaseModel):
    supplier: SupplierRef
    price: float  # Denars without VAT
    # How the price is known: only_offer (the Lot's one Offer), equal_offers (the Lot's
    # highest and lowest offer are equal), contract_value (the Contract's value matches it),
    # or other_of_two (the other Offer of a two-Offer Lot whose Supplier's is known)
    source: str


class Award(BaseModel):
    lot_number: int
    subject: str  # The Lot's
    contract_id: UUID
    supplier: SupplierRef
    number_of_offers: int | None
    highest_offer: float | None  # Denars without VAT; null when unknown
    lowest_offer: float | None
    offers_are_unit_prices: bool  # Then highest and lowest are prices per unit, not totals
    offers: list[Offer]  # Only those whose price is known, lowest first


class Contract(BaseModel):
    id: UUID
    contract_number: str | None  # The Buyer's own number for it
    supplier: SupplierRef
    group_members: list[SupplierRef]  # The other members of the Supplier's joint Offer
    subcontractors: list[SupplierRef]
    lot_numbers: list[int]
    value_with_vat: float | None  # Denars
    value_without_vat: float | None  # Denars; for a framework agreement, its ceiling
    signed_on: date | None
    published_at: datetime | None
    is_framework_agreement: bool
    duration: Duration | None  # As signed; null where the record gives none
    annexes: list[Annex]  # Oldest first
    realization: Realization | None  # Null until the Buyer reports it
    portal_url: str  # The Contract's page on e-nabavki


class TenderContracts(BaseModel):
    """What a Tender's Contracts tell: its Bidders, Awards and Contracts."""

    bidders: list[SupplierRef]  # The Bidders its Contracts name, by name
    # Whether those are exactly the Bidders of each Lot: only for an undivided Tender.
    # Null while the Tender has no Contracts.
    bidders_exact_per_lot: bool | None
    awards: list[Award]  # By Lot
    contracts: list[Contract]  # By the day they were signed


def of_tender(connection: Connection, tender_id: UUID) -> TenderContracts:
    """The Tender's Contracts, Awards and Bidders."""
    contracts = connection.execute(
        select(contract, *supplier_columns())
        .join(supplier, supplier.c.id == contract.c.supplier_id)
        .where(contract.c.tender_id == tender_id)
        .order_by(
            contract.c.signed_on.asc().nulls_last(), contract.c.contract_number, contract.c.id
        )
    ).all()
    if not contracts:
        return TenderContracts(bidders=[], bidders_exact_per_lot=None, awards=[], contracts=[])
    ids = [row.id for row in contracts]
    parties = connection.execute(
        select(bidder.c.contract_id, bidder.c.role, *supplier_columns())
        .join(supplier, supplier.c.id == bidder.c.supplier_id)
        .where(bidder.c.contract_id.in_(ids))
        .order_by(supplier.c.name, supplier.c.id)
    ).all()
    awards = _awards(connection, ids)
    later = after_signing.of_contracts(connection, ids)
    return TenderContracts(
        bidders=list(
            {row.ref_id: supplier_ref(row) for row in parties if row.role == "bidder"}.values()
        ),
        bidders_exact_per_lot=all(row.bidders_exact_per_lot for row in contracts),
        awards=awards,
        contracts=[
            Contract(
                id=row.id,
                contract_number=row.contract_number,
                supplier=supplier_ref(row),
                group_members=_named(parties, row.id, "group_member"),
                subcontractors=_named(parties, row.id, "subcontractor"),
                lot_numbers=[award.lot_number for award in awards if award.contract_id == row.id],
                value_with_vat=amount(row.value_with_vat),
                value_without_vat=amount(row.value_without_vat),
                signed_on=row.signed_on,
                published_at=utc(row.published_at),
                is_framework_agreement=row.is_framework_agreement,
                duration=after_signing.duration(row),
                annexes=later.annexes.get(row.id, []),
                realization=later.realizations.get(row.id),
                portal_url=row.portal_url,
            )
            for row in contracts
        ],
    )


def _awards(connection: Connection, contract_ids: list[UUID]) -> list[Award]:
    offers = connection.execute(
        select(
            offer.c.contract_id,
            offer.c.lot_number,
            offer.c.price,
            offer.c.source,
            *supplier_columns(),
        )
        .join(supplier, supplier.c.id == offer.c.supplier_id)
        .where(offer.c.contract_id.in_(contract_ids))
        .order_by(offer.c.price, supplier.c.name)
    ).all()
    awards = connection.execute(
        select(award, *supplier_columns())
        .join(contract, contract.c.id == award.c.contract_id)
        .join(supplier, supplier.c.id == contract.c.supplier_id)
        .where(award.c.contract_id.in_(contract_ids))
        .order_by(award.c.lot_number, contract.c.signed_on.asc().nulls_last(), contract.c.id)
    ).all()
    return [
        Award(
            lot_number=row.lot_number,
            subject=row.subject,
            contract_id=row.contract_id,
            supplier=supplier_ref(row),
            number_of_offers=row.number_of_offers,
            highest_offer=amount(row.highest_offer),
            lowest_offer=amount(row.lowest_offer),
            offers_are_unit_prices=row.offers_are_unit_prices,
            offers=[
                Offer(supplier=supplier_ref(known), price=float(known.price), source=known.source)
                for known in offers
                if (known.contract_id, known.lot_number) == (row.contract_id, row.lot_number)
            ],
        )
        for row in awards
    ]


def supplier_columns() -> list[Label[object]]:
    """The columns `supplier_ref` reads: a Supplier's, named apart from any table's own."""
    return [
        supplier.c.id.label("ref_id"),
        supplier.c.name.label("ref_name"),
        supplier.c.is_sole_trader.label("ref_is_sole_trader"),
        supplier.c.is_foreign.label("ref_is_foreign"),
    ]


def supplier_ref(row: Row[*tuple[object, ...]]) -> SupplierRef:
    """The Supplier a row selected with `supplier_columns` names."""
    return SupplierRef(
        id=row.ref_id,
        name=row.ref_name,
        is_sole_trader=row.ref_is_sole_trader,
        is_foreign=row.ref_is_foreign,
    )


def _named(parties: Sequence[Row[object]], contract_id: UUID, role: str) -> list[SupplierRef]:
    return [
        supplier_ref(row) for row in parties if row.contract_id == contract_id and row.role == role
    ]
