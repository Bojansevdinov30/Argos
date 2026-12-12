"""Recorded Annex records, and pointing them at the Contracts the tests have.

Two sets of real, masked records (the portal's notification of a change to a concluded
contract, which is the Contract's record with the change laid over it):
- the annexes recording (tests/fixtures/e_nabavki/annexes/), as the recorder fetched it:
  notice 20643/2025's Annex, which only sets a duration of 14 months, and notice
  16638/2025's second Annex, which raises the value from 16,737,933.02 to 17,634,854.62
  and sets a duration of 19 months;
- the annex cases (tests/fixtures/e_nabavki/annex-cases/), copied from a backfill's
  snapshot log by tests/fixtures/copy_from_log.py. `cases.json` says what each shows.

No recorded Annex changes a recorded Contract (last week's Annexes change older
Contracts), so a test that needs one points an Annex at a Contract (see `annexing`).
"""

from typing import Any

from sqlalchemy import Engine

from scraper.kinds import ANNEX_DETAIL
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.portal import FIXTURES, Exchange, load_recording
from tests.support.records import changed

_CASES = CopiedCases("annex-cases")
CASE_NAMES = _CASES.names


def recorded(notice_number: str) -> Exchange:
    """The annexes recording's Annex of the notice with this number."""
    for exchange in load_recording(FIXTURES / "annexes").exchanges:
        if exchange.url == ANNEX_DETAIL.url and exchange.json()["DecisionNumber"] == notice_number:
            return exchange
    raise KeyError(notice_number)


def recorded_annexes() -> tuple[Exchange, ...]:
    """Both Annexes of the annexes recording."""
    return (recorded("20643/2025"), recorded("16638/2025"))


def case(name: str) -> Exchange:
    """The Annex record of one case, under the request that fetched it."""
    return _CASES.exchange(name)


def every_annex() -> tuple[Exchange, ...]:
    """Every recorded Annex record: the cases, then the recording's."""
    return (*(case(name) for name in CASE_NAMES), *recorded_annexes())


def annexing(annex: Exchange, contract: Exchange) -> Exchange:
    """The Annex record relabelled as an Annex of this Contract record.

    A test-only stand-in: the recordings hold no real pair of a Contract and its Annex.
    Only the Contract's id and the notice number change, to the Contract record's, so
    the Annex keeps its own values, duration, legal ground and reason.
    """
    target = contract.json()

    def relabel(record: dict[str, Any]) -> None:
        record["Id"] = target["Id"]
        record["DecisionNumber"] = target["DecisionNumber"]

    return changed(annex, relabel)


def load(engine: Engine, *exchanges: Exchange) -> None:
    """Store the exchanges (by default every recorded Annex), then run the pipeline."""
    records.load(engine, exchanges or every_annex())
