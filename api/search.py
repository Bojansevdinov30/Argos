"""Search: one query finds Tenders by notice number, Buyers by name and Suppliers by ЕМБС
or by any spelling of their name.

Names match whatever their case, Cyrillic included, and whichever of two look-alike letters
they are spelled with: the query and the names are both lower-cased, and their Latin letters
that look like Cyrillic ones become those Cyrillic ones (pipeline/reading.py). Postgres
lowers text by the database's locale.

Every match is a LIKE that reads the whole table: no index serves it. If search gets slow
as the tables grow, a trigram index (pg_trgm) on the folded names is the follow-up.
"""

import re

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, case, false, func, or_, select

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
from api.values import embs
from db.schema import buyer, supplier, supplier_alias, tender
from pipeline.reading import LOOKALIKE_CYRILLIC, LOOKALIKE_LATIN

router = APIRouter(prefix=f"{paths.API}/search")

MIN_LENGTH = 2  # Characters a query needs, spaces around it not counted
MAX_LENGTH = 200
RESULTS_PER_KIND = 20

_NUMBER_PART = re.compile(r"\d+")  # A notice number is the number, a slash and the year
_LOOKALIKES = str.maketrans(LOOKALIKE_LATIN, LOOKALIKE_CYRILLIC)


class FoundSupplier(ListedSupplier):
    matched_alias: str | None  # The other spelling the query found, when the name lacks it


class SearchResults(BaseModel):
    """What the query found of each kind: at most RESULTS_PER_KIND of each."""

    too_short: bool  # The query was shorter than min_length, so nothing was looked for
    min_length: int
    tenders: Found[FoundTender]
    buyers: Found[FoundBuyer]
    suppliers: Found[FoundSupplier]


@router.get("")
def search(
    connection: DatabaseConnection, q: str = Query("", max_length=MAX_LENGTH)
) -> SearchResults:
    """Tenders whose notice number the query gives (its number alone finds that number of
    every year), Buyers whose name contains it, and Suppliers whose ЕМБС it is or whose name,
    in any of its spellings, contains it. At most 20 of each kind."""
    query = " ".join(q.split())
    if len(query) < MIN_LENGTH:
        return SearchResults(
            too_short=True,
            min_length=MIN_LENGTH,
            tenders=_found([]),
            buyers=_found([]),
            suppliers=_found([]),
        )
    return SearchResults(
        too_short=False,
        min_length=MIN_LENGTH,
        tenders=_found(_tenders(connection, query)),
        buyers=_found(_buyers(connection, query)),
        suppliers=_found(_suppliers(connection, query)),
    )


def _found[T](results: list[T]) -> Found[T]:
    """The first RESULTS_PER_KIND of the results (asked for one more than that), and whether
    there were more."""
    return Found(results=results[:RESULTS_PER_KIND], has_more=len(results) > RESULTS_PER_KIND)


def _contains(text: ColumnElement[str], query: str) -> ColumnElement[bool]:
    """Whether the text contains the query, both folded alike (see the module's docstring)."""
    folded_text = func.translate(func.lower(text), LOOKALIKE_LATIN, LOOKALIKE_CYRILLIC)
    return folded_text.contains(query.lower().translate(_LOOKALIKES), autoescape=True)


def _tenders(connection: DatabaseConnection, query: str) -> list[FoundTender]:
    rows = connection.execute(
        select(*TENDER_COLUMNS)
        .select_from(TENDER_ROWS)
        .where(_notice_number_matches(query))
        .order_by(tender.c.published_at.desc().nulls_last(), tender.c.id)
        .limit(RESULTS_PER_KIND + 1)
    ).all()
    return [found_tender(row) for row in rows]


def _notice_number_matches(query: str) -> ColumnElement[bool]:
    """The whole number part of a notice number finds that number of every year; anything
    else finds the notice numbers it begins. Notice numbers have no letters to fold."""
    if _NUMBER_PART.fullmatch(query):
        return tender.c.notice_number.startswith(f"{query}/")
    return tender.c.notice_number.startswith(query, autoescape=True)


def _buyers(connection: DatabaseConnection, query: str) -> list[FoundBuyer]:
    rows = connection.execute(
        select(*BUYER_COLUMNS)
        .where(_contains(buyer.c.name, query))
        .order_by(buyer.c.name, buyer.c.id)
        .limit(RESULTS_PER_KIND + 1)
    ).all()
    return [found_buyer(row) for row in rows]


def _suppliers(connection: DatabaseConnection, query: str) -> list[FoundSupplier]:
    name_matches = _contains(supplier.c.name, query)
    alias_matches = _contains(supplier_alias.c.name, query)
    # One pass over the spellings finds the Suppliers; only those found look up which one.
    by_alias = select(supplier_alias.c.supplier_id).where(alias_matches)
    matched_alias = (
        select(func.min(supplier_alias.c.name))
        .where(supplier_alias.c.supplier_id == supplier.c.id, alias_matches)
        .scalar_subquery()
    )
    rows = connection.execute(
        select(
            *SUPPLIER_COLUMNS,
            case((name_matches, None), else_=matched_alias).label("matched_alias"),
        )
        .where(
            or_(
                supplier.c.id == query if embs(query) else false(),
                name_matches,
                supplier.c.id.in_(by_alias),
            )
        )
        .order_by(supplier.c.name, supplier.c.id)
        .limit(RESULTS_PER_KIND + 1)
    ).all()
    return [
        FoundSupplier(**listed_supplier(row).model_dump(), matched_alias=row.matched_alias)
        for row in rows
    ]
