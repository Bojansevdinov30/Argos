"""What became of Contracts after they were signed: their Annexes, and how far they were
realized and paid."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Connection, Row, select

from api.values import amount, utc
from db.schema import annex, realized_contract


class Duration(BaseModel):
    """How long a Contract runs, in whichever of these terms the record gives."""

    months: int | None
    days: int | None
    starts_on: date | None
    ends_on: date | None


class DurationChange(BaseModel):
    """How much longer (or, negative, shorter) an Annex makes a Contract than it was signed
    for: in days where both give an end date, else in months or in days. Only one is set."""

    months: int | None
    days: int | None


class LegalGround(BaseModel):
    code: int  # The portal's code for the ground
    text: str  # The ground, in the law's words


class Annex(BaseModel):
    id: UUID
    published_at: datetime | None
    old_value_with_vat: float | None  # Denars: the value before this Annex
    new_value_with_vat: float | None  # Denars
    value_increase_percent: float | None  # Of the old value; negative for a cut
    changes_duration: bool
    duration: Duration | None  # The duration it sets, where it says
    duration_change: DurationChange | None  # Null where it can't be measured
    legal_grounds: list[LegalGround]
    reason: str | None  # The Buyer's, in its words
    portal_url: str  # The Annex's page on e-nabavki


class Realization(BaseModel):
    """The Buyer's latest report of how far a Contract was realized and paid."""

    extent: str | None  # full, partial or not_realized
    contract_value_with_vat: float | None  # Denars, as the report gives it, after any Annexes
    realized_value_with_vat: float | None  # Denars
    paid_value_with_vat: float | None  # Denars
    published_at: datetime | None
    portal_url: str  # The report's page on e-nabavki


@dataclass(frozen=True)
class AfterSigning:
    """The Annexes of each Contract, oldest first, and its latest report on realization."""

    annexes: dict[UUID, list[Annex]]
    realizations: dict[UUID, Realization]


def of_contracts(connection: Connection, contract_ids: list[UUID]) -> AfterSigning:
    """The Annexes and the latest realization report of each of these Contracts."""
    annexes: defaultdict[UUID, list[Annex]] = defaultdict(list)
    for row in connection.execute(
        select(annex)
        .where(annex.c.contract_id.in_(contract_ids))
        .order_by(annex.c.published_at.asc().nulls_last(), annex.c.id)
    ):
        annexes[row.contract_id].append(_annex(row))
    realizations: dict[UUID, Realization] = {}
    for row in connection.execute(
        select(realized_contract)
        .where(realized_contract.c.contract_id.in_(contract_ids))
        .order_by(realized_contract.c.published_at.asc().nulls_first(), realized_contract.c.id)
    ):
        realizations[row.contract_id] = _realization(row)  # The latest wins
    return AfterSigning(annexes=dict(annexes), realizations=realizations)


def duration(row: Row[object]) -> Duration | None:
    """The duration a contract or annex row gives, or None where it gives none of it."""
    given = Duration(
        months=row.duration_months,
        days=row.duration_days,
        starts_on=row.starts_on,
        ends_on=row.ends_on,
    )
    return given if any(value is not None for value in given.model_dump().values()) else None


def _annex(row: Row[object]) -> Annex:
    change = row.duration_change_months, row.duration_change_days
    return Annex(
        id=row.id,
        published_at=utc(row.published_at),
        old_value_with_vat=amount(row.old_value_with_vat),
        new_value_with_vat=amount(row.new_value_with_vat),
        value_increase_percent=amount(row.value_increase_percent),
        changes_duration=row.changes_duration,
        duration=duration(row),
        duration_change=(
            DurationChange(months=change[0], days=change[1]) if change != (None, None) else None
        ),
        legal_grounds=[
            LegalGround(code=code, text=text)
            for code, text in zip(row.legal_ground_codes, row.legal_grounds, strict=True)
        ],
        reason=row.reason,
        portal_url=row.portal_url,
    )


def _realization(row: Row[object]) -> Realization:
    return Realization(
        extent=row.extent,
        contract_value_with_vat=amount(row.contract_value_with_vat),
        realized_value_with_vat=amount(row.realized_value_with_vat),
        paid_value_with_vat=amount(row.paid_value_with_vat),
        published_at=utc(row.published_at),
        portal_url=row.portal_url,
    )
