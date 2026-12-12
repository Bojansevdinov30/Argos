"""Recorded cancellations, and putting pages of the cancellations list in the snapshot log.

Two sets of real, masked rows of the cancellations list (the portal reads cancellations
from the list alone, so each row is the whole record):
- the cancellations recording (tests/fixtures/e_nabavki/cancellations/), a page of two
  rows as the recorder fetched it: notice 17174/2026, cancelled for flaws in its tender
  documentation, with the Buyer's explanation, and notice 17212/2026, which the State
  Appeals Commission cancelled; both whole Tenders;
- the cancellation cases (tests/fixtures/e_nabavki/cancellation-cases/), copied from a
  backfill's snapshot log by tests/fixtures/copy_from_log.py. `cases.json` says what
  each shows. The whole-tender case is a real pair with the notice of notice-cases
  (see `cancelled_notice`).

A test that needs a cancelled Tender of the notices recording points a row at one of its
notices (see `cancelling`).
"""

import copy
import json
from typing import Any

from sqlalchemy import Engine

from scraper.kinds import CANCELLATIONS
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.portal import FIXTURES, Exchange, load_recording

Row = dict[str, Any]

_CASES = CopiedCases("cancellation-cases")
CASE_NAMES = _CASES.names
_NOTICES = CopiedCases("notice-cases")


def recorded_page() -> Exchange:
    """The cancellations recording's page: notices 17174/2026 and 17212/2026."""
    (page,) = load_recording(FIXTURES / "cancellations").exchanges
    return page


def recorded_rows() -> list[Row]:
    """The rows of the recording's page."""
    rows: list[Row] = recorded_page().json()["data"]
    return rows


def case(name: str) -> Row:
    """The list row of one case."""
    return _CASES.row(name)


def cancelled_notice() -> Exchange:
    """Notice 21453/2026's detail record, which the whole-tender case cancels: a real pair,
    copied from a backfill's snapshot log."""
    return _NOTICES.exchange("cancelled")


def case_page(name: str) -> Exchange:
    """The list page the case's row was on, as it would be with that row alone."""
    return page([case(name)], _CASES.request_body(name))


def every_page() -> tuple[Exchange, ...]:
    """Every recorded page: the recording's, then the cases'."""
    return (recorded_page(), *(case_page(name) for name in CASE_NAMES))


def page(rows: list[Row], request_body: str | None = None) -> Exchange:
    """A page of the cancellations list holding these rows, under the request for it.

    By default, the request of the recording's page: a later answer to it.
    """
    body = {"draw": 1, "data": rows, "recordsTotal": len(rows), "recordsFiltered": len(rows)}
    return Exchange(
        CANCELLATIONS.list_url,
        request_body or recorded_page().request_body,
        json.dumps(body, ensure_ascii=False).encode(),
    )


def cancelling(row: Row, notice: Exchange) -> Row:
    """The row relabelled as a cancellation of this notice's Tender.

    A test-only stand-in: the recordings hold no real pair of a notice and its
    cancellation. Only the Tender's id and the notice number change, to the notice's,
    so the row keeps its own reason, explanation and extent.
    """
    target = notice.json()
    relabelled = copy.deepcopy(row)
    relabelled["EntityId"] = target["Id"]
    relabelled["ProcessNumber"] = target["DecisionNumber"]
    return relabelled


def load(engine: Engine, *pages: Exchange) -> None:
    """Store the pages (by default every recorded page), then run the pipeline."""
    records.load(engine, pages or every_page())
