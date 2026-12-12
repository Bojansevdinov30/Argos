"""The ranked lists: the Tenders, Buyers and Suppliers with the highest Risk Scores, to
review first. A Risk Score is a prompt for review, never a verdict (ADR-0001).

A list is ordered by one score, the composite or one Scheme Family's (`sort`), and holds
only the subjects that have it: a score of null is "no data", never 0. Each subject comes
with every Risk Score, never the composite alone, and with what explains them: for each
Risk Indicator whose results count for it (docs/indicator-catalogue.md, "Scoring"), how
many of those results are triggered, not triggered and without data.

A request makes three queries: the page's subjects in order, with what names them; their
Risk Scores; and the counts of their results. The order reads the triggered results of
every subject of the kind, for its second key; the counts are computed for the page's
subjects only, through the indexes on the result's subject columns.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import (
    Column,
    ColumnElement,
    FromClause,
    Text,
    TextClause,
    cast,
    func,
    select,
    text,
)

from api import paths
from api.database import DatabaseConnection
from api.lists import (
    BUYER_COLUMNS,
    SUPPLIER_COLUMNS,
    TENDER_COLUMNS,
    TENDER_ROWS,
    Found,
    FoundBuyer,
    FoundTender,
    ListedSupplier,
    found_buyer,
    found_tender,
    listed_supplier,
)
from api.risk import RiskScores, Texts, scores_of_each
from db.schema import buyer, indicator_result, risk_score, supplier
from pipeline.catalogue import (
    CATALOGUE,
    COMPOSITE,
    NO_DATA,
    NOT_TRIGGERED,
    TRIGGERED,
    Level,
    SchemeFamily,
    State,
    SubjectType,
    supplier_may_receive_a_risk_score,
)

router = APIRouter(prefix=f"{paths.API}/rankings")

DEFAULT_LIMIT = 50
MAX_LIMIT = 100

Sort = Literal["composite", SchemeFamily]
SortQuery = Annotated[
    Sort, Query(description="The score to rank by: the composite, or one Scheme Family's.")
]
LimitQuery = Annotated[int, Query(ge=1, le=MAX_LIMIT, description="How many to return.")]
OffsetQuery = Annotated[int, Query(ge=0, description="How many of the first to skip.")]


class IndicatorCounts(BaseModel):
    """How the results of one Risk Indicator that count for the subject came out."""

    indicator_id: str
    indicator_name: Texts
    family: SchemeFamily
    level: Level  # What its results are about: Lots, Contracts or Buyer–Supplier pairs
    triggered: int
    not_triggered: int
    no_data: int


class Ranked[T](BaseModel):
    """One subject of a ranked list: what names it, its Risk Scores, and what explains them."""

    subject: T
    risk_scores: RiskScores
    # Each indicator with results that count for the subject, in the catalogue's order.
    indicators: list[IndicatorCounts]


@dataclass(frozen=True)
class _Kind[T]:
    """One kind of subject, as a list reads it."""

    subject_type: SubjectType
    result_column: Column[Any]  # The column of indicator_result naming the subject
    subjects: FromClause  # Where its rows are read from
    columns: Sequence[ColumnElement[Any]]  # The columns a row is read by, its id first
    named: Callable[[Any], T]  # A row of those columns, as the list names the subject
    # A subject's id (risk_score keeps it as text) as result_column holds it.
    key: Callable[[str], Any] = str
    condition: ColumnElement[bool] | TextClause | None = None  # Which may be listed at all


_TENDERS = _Kind(
    "tender",
    indicator_result.c.tender_id,
    TENDER_ROWS,
    TENDER_COLUMNS,
    found_tender,
    key=UUID,
)
_BUYERS = _Kind("buyer", indicator_result.c.buyer_id, buyer, BUYER_COLUMNS, found_buyer)
_SUPPLIERS = _Kind(
    "supplier",
    indicator_result.c.supplier_id,
    supplier,
    SUPPLIER_COLUMNS,
    listed_supplier,
    # The scorer writes no Risk Score for any other Supplier: this keeps the list to it too.
    condition=text(supplier_may_receive_a_risk_score(supplier.name)),
)


@router.get("/tenders")
def tenders(
    connection: DatabaseConnection,
    sort: SortQuery = COMPOSITE,
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
) -> Found[Ranked[FoundTender]]:
    """The Tenders with the highest Risk Scores, by the composite or one Scheme Family.

    Only Tenders with that score are listed (null is no data, never 0). The order: that
    score, highest first; then the number of triggered results that count for the Tender
    (its Lots' and Contracts'), most first; then that score's coverage, highest first; then
    the Tender's id, byte-wise.
    """
    return _ranked(connection, _TENDERS, sort, limit, offset)


@router.get("/buyers")
def buyers(
    connection: DatabaseConnection,
    sort: SortQuery = COMPOSITE,
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
) -> Found[Ranked[FoundBuyer]]:
    """The Buyers with the highest Risk Scores, by the composite or one Scheme Family.

    Only Buyers with that score are listed (null is no data, never 0). The order: that
    score, highest first; then the number of triggered results that count for the Buyer
    (its Buyer–Supplier pairs'), most first; then that score's coverage, highest first;
    then the Buyer's id, byte-wise.
    """
    return _ranked(connection, _BUYERS, sort, limit, offset)


@router.get("/suppliers")
def suppliers(
    connection: DatabaseConnection,
    sort: SortQuery = COMPOSITE,
    limit: LimitQuery = DEFAULT_LIMIT,
    offset: OffsetQuery = 0,
) -> Found[Ranked[ListedSupplier]]:
    """The Suppliers with the highest Risk Scores, by the composite or one Scheme Family.

    Only Suppliers that may receive a Risk Score and have that score are listed (null is no
    data, never 0); no party that could be a natural person is (ADR-0001). The order: that
    score, highest first; then the number of triggered results that count for the Supplier
    (its Buyer–Supplier pairs'), most first; then that score's coverage, highest first;
    then the Supplier's id, byte-wise.
    """
    return _ranked(connection, _SUPPLIERS, sort, limit, offset)


def _counting(subject_type: SubjectType) -> list[str]:
    """The indicators whose results count for this kind of subject."""
    return [
        indicator.id
        for indicator in CATALOGUE
        if any(rule.subject_type == subject_type for rule in indicator.counts_for)
    ]


def _ranked[T](
    connection: DatabaseConnection, kind: _Kind[T], sort: Sort, limit: int, offset: int
) -> Found[Ranked[T]]:
    counting = _counting(kind.subject_type)
    column = kind.result_column
    triggered_results = (
        select(cast(column, Text).label("subject_id"), func.count().label("triggered"))
        .where(
            column.is_not(None),
            indicator_result.c.state == TRIGGERED,
            indicator_result.c.indicator_id.in_(counting),
        )
        .group_by(column)
        .cte("triggered_results")
    )
    triggered = func.coalesce(triggered_results.c.triggered, 0).label("triggered")
    subject_id = risk_score.c.subject_id
    query = (
        select(subject_id, *kind.columns)
        .select_from(
            risk_score.join(kind.subjects, cast(kind.columns[0], Text) == subject_id).outerjoin(
                triggered_results, triggered_results.c.subject_id == subject_id
            )
        )
        .where(
            risk_score.c.subject_type == kind.subject_type,
            risk_score.c.family == sort,
            risk_score.c.score.is_not(None),
        )
        .order_by(
            risk_score.c.score.desc(),
            triggered.desc(),
            risk_score.c.coverage.desc(),
            subject_id.collate("C"),
        )
        .limit(limit + 1)
        .offset(offset)
    )
    if kind.condition is not None:
        query = query.where(kind.condition)
    rows = connection.execute(query).all()
    page = rows[:limit]
    ids = [row.subject_id for row in page]
    scores = scores_of_each(connection, kind.subject_type, ids)
    counts = _counts(connection, kind, counting, ids)
    return Found(
        results=[
            Ranked(
                subject=kind.named(row),
                risk_scores=scores[row.subject_id],
                indicators=counts.get(row.subject_id, []),
            )
            for row in page
        ],
        has_more=len(rows) > limit,
    )


def _counts(
    connection: DatabaseConnection, kind: _Kind[Any], counting: list[str], ids: list[str]
) -> dict[str, list[IndicatorCounts]]:
    """The counts of the results that count for each of these subjects, by indicator in the
    catalogue's order and by state."""
    if not ids:
        return {}
    column = kind.result_column
    by_state: dict[tuple[str, str], dict[State, int]] = {}
    for row in connection.execute(
        select(
            cast(column, Text).label("subject_id"),
            indicator_result.c.indicator_id,
            indicator_result.c.state,
            func.count().label("results"),
        )
        .where(
            column.in_([kind.key(i) for i in ids]),
            indicator_result.c.indicator_id.in_(counting),
        )
        .group_by(column, indicator_result.c.indicator_id, indicator_result.c.state)
    ):
        by_state.setdefault((row.subject_id, row.indicator_id), {})[row.state] = row.results
    return {
        subject_id: [
            IndicatorCounts(
                indicator_id=indicator.id,
                indicator_name=Texts(**vars(indicator.name)),
                family=indicator.family,
                level=indicator.level,
                triggered=states.get(TRIGGERED, 0),
                not_triggered=states.get(NOT_TRIGGERED, 0),
                no_data=states.get(NO_DATA, 0),
            )
            for indicator in CATALOGUE
            if (states := by_state.get((subject_id, indicator.id))) is not None
        ]
        for subject_id in ids
    }
