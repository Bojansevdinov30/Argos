"""Buyers: one Buyer's spending in a period, as the Buyer page shows it.

What its figures mean:
- The period is two days, both included: `from` and `to`, as ISO dates. Without `to` it
  ends today, in Skopje; without `from` it starts a year before it ends. So by default it
  is the last 12 months.
- Spending is the value with VAT of what the Buyer bought in the period: the Contracts it
  signed (by the day each was signed), the Contracts it concluded under framework
  agreements (by the day each was concluded) and its Direct Purchases (by the day of each
  purchase). Values are as signed: Annexes are not added. With VAT, because the Direct
  Purchases list gives no value without it; that its ContractPrice is with VAT is inferred
  from the Contracts list, whose same column matches the Contract records' value with VAT
  (see pipeline/direct_purchases.py). A row without a value is counted, but adds nothing;
  one without a day is in no period.
- Framework agreements are counted apart, at their values, which are ceilings and not
  what was spent: what was bought under them is in the Contracts concluded under them.
- The Procedure Type mix: for each Procedure Type, the Tenders the Buyer published in the
  period, and the Contracts it signed in it, framework agreements excepted.
- The top Suppliers are the ten with the most of the spending.
- Direct Purchases are summed for every year, whatever the period, by the year of the
  purchase; within each year by contract type, and by category of special services for
  the rows that name one.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import (
    ColumnElement,
    Connection,
    Integer,
    and_,
    cast,
    desc,
    func,
    literal,
    select,
    union_all,
)

from api import paths, risk
from api.contracts import SupplierRef, supplier_columns, supplier_ref
from api.database import DatabaseConnection
from api.risk import EvidenceCard, RiskScores
from db.schema import buyer, call_off, contract, direct_purchase, supplier, tender
from pipeline.reading import PORTAL_TIME_ZONE

router = APIRouter(prefix=f"{paths.API}/buyers")

_TOP_SUPPLIERS = 10


class Period(BaseModel):
    """The days the figures are for, both included."""

    first_day: date = Field(serialization_alias="from")
    last_day: date = Field(serialization_alias="to")


class Totals(BaseModel):
    count: int
    value_with_vat: float  # Denars; 0 when there are none


_NONE = Totals(count=0, value_with_vat=0.0)


class Spending(BaseModel):
    value_with_vat: float  # Denars: the next three together
    contracts: Totals  # Signed in the period, framework agreements excepted
    call_offs: Totals  # Contracts concluded under framework agreements in the period
    direct_purchases: Totals  # Made in the period
    framework_agreements: Totals  # Signed in the period, at their ceilings: not spending


class ProcedureTypeShare(BaseModel):
    procedure_type: str | None  # The portal's code, e.g. Open; null where none is known
    tenders: int  # Published in the period
    contracts: Totals  # Signed in the period, framework agreements excepted


class TopSupplier(BaseModel):
    supplier: SupplierRef
    value_with_vat: float  # Denars: what spending counts of it in the period
    contracts: int
    call_offs: int  # Contracts concluded under framework agreements
    direct_purchases: int


class ContractTypeTotals(Totals):
    contract_type: str | None  # Goods, Services or Works; null where the row gives none


class CategoryTotals(Totals):
    service_category: str  # As the portal names it, in English: Hotel and catering services


class YearOfDirectPurchases(Totals):
    year: int
    contract_types: list[ContractTypeTotals]  # Goods, Services, Works, then any other
    service_categories: list[CategoryTotals]  # Only the rows that name a category


class Buyer(BaseModel):
    id: str
    name: str
    address: str | None  # Null for a Buyer that only the Direct Purchases list names
    city: str | None
    category: str | None  # The kind of institution, as the portal words it
    period: Period
    spending: Spending
    procedure_types: list[ProcedureTypeShare]  # The most spending first
    top_suppliers: list[TopSupplier]  # The most spending first
    direct_purchases_by_year: list[YearOfDirectPurchases]  # Newest first
    risk_scores: RiskScores  # Per Scheme Family and composite, each with its coverage
    # The Risk Indicator results about its Buyer–Supplier pairs, with their evidence cards.
    indicator_results: list[EvidenceCard]


@router.get(
    "/{buyer_id}",
    responses={
        404: {"description": "No such Buyer"},
        422: {"description": "A period that ends before it starts"},
    },
)
def buyer_detail(
    buyer_id: str,
    connection: DatabaseConnection,
    first_day: Annotated[
        date | None, Query(alias="from", description="The period's first day.")
    ] = None,
    last_day: Annotated[
        date | None, Query(alias="to", description="The period's last day; today by default.")
    ] = None,
) -> Buyer:
    """One Buyer: its details, its spending in a period, its Procedure Type mix and top
    Suppliers in that period, its Direct Purchases summed per year, and its Risk Scores
    and its pairs' Risk Indicator results with their evidence (whatever the period)."""
    row = connection.execute(select(buyer).where(buyer.c.id == buyer_id)).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="buyer_not_found")
    period = _period(first_day, last_day)
    return Buyer(
        id=row.id,
        name=row.name,
        address=row.address,
        city=row.city,
        category=row.category,
        period=period,
        spending=_spending(connection, row.id, period),
        procedure_types=_procedure_types(connection, row.id, period),
        top_suppliers=_top_suppliers(connection, row.id, period),
        direct_purchases_by_year=_direct_purchases_by_year(connection, row.id),
        risk_scores=risk.scores_of(connection, "buyer", row.id),
        indicator_results=risk.results_of_buyer(connection, row.id),
    )


def _period(first_day: date | None, last_day: date | None) -> Period:
    last = last_day or datetime.now(PORTAL_TIME_ZONE).date()
    first = first_day or _a_year_before(last) + timedelta(days=1)
    if first > last:
        raise HTTPException(status_code=422, detail="period_ends_before_it_starts")
    return Period(first_day=first, last_day=last)


def _a_year_before(day: date) -> date:
    """The same day a year earlier; for 29 February, the 28th."""
    return day.replace(year=day.year - 1, day=min(day.day, 28) if day.month == 2 else day.day)


def _spending(connection: Connection, buyer_id: str, period: Period) -> Spending:
    by_kind = {
        is_framework_agreement: _totals(count, value)
        for is_framework_agreement, count, value in connection.execute(
            select(
                contract.c.is_framework_agreement,
                func.count(),
                func.sum(contract.c.value_with_vat),
            )
            .where(_signed_in(buyer_id, period))
            .group_by(contract.c.is_framework_agreement)
        )
    }
    contracts = by_kind.get(False, _NONE)
    call_offs = _summed(connection, call_off.c.value_with_vat, _concluded_in(buyer_id, period))
    purchases = _summed(
        connection, direct_purchase.c.value_with_vat, _purchased_in(buyer_id, period)
    )
    return Spending(
        value_with_vat=sum(totals.value_with_vat for totals in (contracts, call_offs, purchases)),
        contracts=contracts,
        call_offs=call_offs,
        direct_purchases=purchases,
        framework_agreements=by_kind.get(True, _NONE),
    )


def _summed(
    connection: Connection, value: ColumnElement[Any], where: ColumnElement[bool]
) -> Totals:
    """How many rows `where` selects, and their values summed."""
    count, total = connection.execute(select(func.count(), func.sum(value)).where(where)).one()
    return _totals(count, total)


def _procedure_types(
    connection: Connection, buyer_id: str, period: Period
) -> list[ProcedureTypeShare]:
    start, end = (
        datetime.combine(day, time(), PORTAL_TIME_ZONE)
        for day in (period.first_day, period.last_day + timedelta(days=1))
    )
    tenders = {
        procedure_type: count
        for procedure_type, count in connection.execute(
            select(tender.c.procedure_type, func.count())
            .where(
                tender.c.buyer_id == buyer_id,
                tender.c.published_at >= start,
                tender.c.published_at < end,
            )
            .group_by(tender.c.procedure_type)
        )
    }
    contracts = {
        procedure_type: _totals(count, value)
        for procedure_type, count, value in connection.execute(
            select(contract.c.procedure_type, func.count(), func.sum(contract.c.value_with_vat))
            .where(_signed_in(buyer_id, period), ~contract.c.is_framework_agreement)
            .group_by(contract.c.procedure_type)
        )
    }
    shares = [
        ProcedureTypeShare(
            procedure_type=procedure_type,
            tenders=tenders.get(procedure_type, 0),
            contracts=contracts.get(procedure_type, _NONE),
        )
        for procedure_type in tenders.keys() | contracts.keys()
    ]
    return sorted(
        shares,
        key=lambda share: (
            -share.contracts.value_with_vat,
            -share.tenders,
            share.procedure_type is None,
            share.procedure_type or "",
        ),
    )


def _top_suppliers(connection: Connection, buyer_id: str, period: Period) -> list[TopSupplier]:
    spent = union_all(
        select(
            contract.c.supplier_id,
            contract.c.value_with_vat.label("value"),
            literal(1).label("contracts"),
            literal(0).label("call_offs"),
            literal(0).label("direct_purchases"),
        ).where(_signed_in(buyer_id, period), ~contract.c.is_framework_agreement),
        select(
            call_off.c.supplier_id, call_off.c.value_with_vat, literal(0), literal(1), literal(0)
        ).where(_concluded_in(buyer_id, period), call_off.c.supplier_id.is_not(None)),
        select(
            direct_purchase.c.supplier_id,
            direct_purchase.c.value_with_vat,
            literal(0),
            literal(0),
            literal(1),
        ).where(_purchased_in(buyer_id, period), direct_purchase.c.supplier_id.is_not(None)),
    ).subquery()
    value = func.coalesce(func.sum(spent.c.value), 0).label("value")
    rows = connection.execute(
        select(
            *supplier_columns(),
            value,
            func.sum(spent.c.contracts).label("contracts"),
            func.sum(spent.c.call_offs).label("call_offs"),
            func.sum(spent.c.direct_purchases).label("direct_purchases"),
        )
        .join_from(spent, supplier, supplier.c.id == spent.c.supplier_id)
        .group_by(supplier.c.id)
        .order_by(desc(value), supplier.c.name, supplier.c.id)
        .limit(_TOP_SUPPLIERS)
    )
    return [
        TopSupplier(
            supplier=supplier_ref(row),
            value_with_vat=float(row.value),
            contracts=row.contracts,
            call_offs=row.call_offs,
            direct_purchases=row.direct_purchases,
        )
        for row in rows
    ]


def _direct_purchases_by_year(connection: Connection, buyer_id: str) -> list[YearOfDirectPurchases]:
    by_type = _per_year(connection, buyer_id, direct_purchase.c.contract_type)
    by_category = _per_year(connection, buyer_id, direct_purchase.c.service_category)
    return [
        YearOfDirectPurchases(
            year=year,
            count=sum(totals.count for _, totals in by_type[year]),
            value_with_vat=sum(totals.value_with_vat for _, totals in by_type[year]),
            contract_types=[
                ContractTypeTotals(contract_type=contract_type, **totals.model_dump())
                for contract_type, totals in by_type[year]
            ],
            service_categories=[
                CategoryTotals(service_category=category, **totals.model_dump())
                for category, totals in by_category.get(year, [])
                if category is not None
            ],
        )
        for year in sorted(by_type, reverse=True)
    ]


def _per_year(
    connection: Connection, buyer_id: str, column: ColumnElement[Any]
) -> dict[int, list[tuple[Any, Totals]]]:
    """The Buyer's Direct Purchases with a day, summed per year of purchase and per value of
    the column, in the column's order (no value last)."""
    year = cast(func.extract("year", direct_purchase.c.purchased_on), Integer)
    per_year: defaultdict[int, list[tuple[Any, Totals]]] = defaultdict(list)
    for purchase_year, key, count, value in connection.execute(
        select(year, column, func.count(), func.sum(direct_purchase.c.value_with_vat))
        .where(direct_purchase.c.buyer_id == buyer_id, direct_purchase.c.purchased_on.is_not(None))
        .group_by(year, column)
        .order_by(column.asc().nulls_last())
    ):
        per_year[purchase_year].append((key, _totals(count, value)))
    return per_year


def _signed_in(buyer_id: str, period: Period) -> ColumnElement[bool]:
    """The Buyer's Contracts signed in the period."""
    return and_(
        contract.c.buyer_id == buyer_id,
        contract.c.signed_on.between(period.first_day, period.last_day),
    )


def _concluded_in(buyer_id: str, period: Period) -> ColumnElement[bool]:
    """The Buyer's Contracts concluded under framework agreements in the period."""
    return and_(
        call_off.c.buyer_id == buyer_id,
        call_off.c.signed_on.between(period.first_day, period.last_day),
    )


def _purchased_in(buyer_id: str, period: Period) -> ColumnElement[bool]:
    """The Buyer's Direct Purchases made in the period."""
    return and_(
        direct_purchase.c.buyer_id == buyer_id,
        direct_purchase.c.purchased_on.between(period.first_day, period.last_day),
    )


def _totals(count: int, value: Decimal | None) -> Totals:
    return Totals(count=count, value_with_vat=float(value or 0))
