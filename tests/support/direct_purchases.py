"""Recorded rows of the Direct Purchases list, and putting its pages in the snapshot log.

Buyers report in this list, quarterly, their Direct Purchases and the Contracts they
concluded under framework agreements (each row is the whole record). Two sets of real,
masked rows:
- the direct-purchases recording (tests/fixtures/e_nabavki/direct-purchases/), a page of
  two rows as the recorder fetched it: a Direct Purchase of coffee by Министерство за
  спорт, and a contract under a framework agreement reported among them, with the
  agreement's Contract record the portal links it to (see `recorded_framework_agreement`);
- the direct-purchase cases (tests/fixtures/e_nabavki/direct-purchase-cases/), copied
  from a backfill's snapshot log by tests/fixtures/copy_from_log.py. `cases.json` says
  what each shows. The cases named call-off-... are Contracts concluded under framework
  agreements, the others Direct Purchases.
"""

import json
from typing import Any

from sqlalchemy import Engine

from scraper.kinds import CONTRACT_DETAIL, DIRECT_PURCHASES
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.portal import FIXTURES, Exchange, load_recording

Row = dict[str, Any]

_CASES = CopiedCases("direct-purchase-cases")
CASE_NAMES = _CASES.names
CALL_OFF_CASES = tuple(name for name in CASE_NAMES if name.startswith("call-off-"))
PURCHASE_CASES = tuple(name for name in CASE_NAMES if name not in CALL_OFF_CASES)
_RECORDING = load_recording(FIXTURES / "direct-purchases")


def recorded_page() -> Exchange:
    """The recording's page: the coffee, and a contract under a framework agreement."""
    (page,) = [e for e in _RECORDING.exchanges if e.url == DIRECT_PURCHASES.list_url]
    return page


def recorded_rows() -> list[Row]:
    """The rows of the recording's page."""
    rows: list[Row] = recorded_page().json()["data"]
    return rows


def recorded_framework_agreement() -> Exchange:
    """The Contract record the portal links the recording's second row to: the framework
    agreement of notice 14171/2026 of ЈЗУ Градска општа болница „8-ми Септември“ Скопје."""
    (record,) = [e for e in _RECORDING.exchanges if e.url == CONTRACT_DETAIL.url]
    return record


def case(name: str) -> Row:
    """The list row of one case."""
    return _CASES.row(name)


def case_pages(*names: str) -> tuple[Exchange, ...]:
    """The list pages these cases' rows were on, as they would be with those rows alone.

    The cases were copied from one page of a backfill's: their rows go on one page under
    its request, since a second page under the same request would supersede the first.
    """
    by_request: dict[str, list[Row]] = {}
    for name in names:
        by_request.setdefault(_CASES.request_body(name), []).append(case(name))
    return tuple(page(rows, request_body) for request_body, rows in by_request.items())


def every_page() -> tuple[Exchange, ...]:
    """Every recorded page: the recording's, then the cases'."""
    return (recorded_page(), *case_pages(*CASE_NAMES))


def page(rows: list[Row], request_body: str | None = None) -> Exchange:
    """A page of the Direct Purchases list holding these rows, under the request for it.

    By default, the request of the recording's page: a later answer to it.
    """
    body = {"draw": 1, "data": rows, "recordsTotal": len(rows), "recordsFiltered": len(rows)}
    return Exchange(
        DIRECT_PURCHASES.list_url,
        request_body or recorded_page().request_body,
        json.dumps(body, ensure_ascii=False).encode(),
    )


def load(engine: Engine, *pages: Exchange) -> None:
    """Store the pages (by default every recorded page), then run the pipeline."""
    records.load(engine, pages or every_page())
