"""What the API returns of lists, such as search results or a ranked list: part of a list,
and the Tenders, Buyers and Suppliers as a list's rows name them, with the columns each row
is read from."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, FromClause

from api.contracts import BuyerRef, SupplierRef
from api.values import embs
from db.schema import buyer, supplier, tender


class Found[T](BaseModel):
    """Part of a list: the results it holds, and whether the list goes on past them."""

    results: list[T]
    has_more: bool  # More follow than the results give


class FoundTender(BaseModel):
    id: UUID
    notice_number: str
    subject: str
    buyer: BuyerRef


class FoundBuyer(BuyerRef):
    city: str | None  # Tells apart Buyers of one name, such as schools named for one person


class ListedSupplier(SupplierRef):
    """A Supplier or Bidder as a list shows it: every party a Contract record names
    (db/schema.py)."""

    embs: str | None  # Null for a party without an ЕМБС, such as a foreign Bidder
    city: str | None


# Each kind of row: the columns it is read from (its id first), from where, and the row.
TENDER_ROWS: FromClause = tender.join(buyer, buyer.c.id == tender.c.buyer_id)
TENDER_COLUMNS: Sequence[ColumnElement[Any]] = (
    tender.c.id,
    tender.c.notice_number,
    tender.c.subject,
    buyer.c.id.label("buyer_id"),
    buyer.c.name.label("buyer_name"),
)
BUYER_COLUMNS: Sequence[ColumnElement[Any]] = (buyer.c.id, buyer.c.name, buyer.c.city)
SUPPLIER_COLUMNS: Sequence[ColumnElement[Any]] = (
    supplier.c.id,
    supplier.c.name,
    supplier.c.city,
    supplier.c.is_sole_trader,
    supplier.c.is_foreign,
)


def found_tender(row: Any) -> FoundTender:
    """A Tender, from a row with the TENDER_COLUMNS."""
    return FoundTender(
        id=row.id,
        notice_number=row.notice_number,
        subject=row.subject,
        buyer=BuyerRef(id=row.buyer_id, name=row.buyer_name),
    )


def found_buyer(row: Any) -> FoundBuyer:
    """A Buyer, from a row with the BUYER_COLUMNS."""
    return FoundBuyer(id=row.id, name=row.name, city=row.city)


def listed_supplier(row: Any) -> ListedSupplier:
    """A Supplier, from a row with the SUPPLIER_COLUMNS."""
    return ListedSupplier(
        id=row.id,
        embs=embs(row.id),
        name=row.name,
        city=row.city,
        is_sole_trader=row.is_sole_trader,
        is_foreign=row.is_foreign,
    )
