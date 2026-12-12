"""Recorded Contract detail records, and loading them for the pipeline.

Two sets of real, masked records (the portal's notification of a concluded contract):
- the contracts recording (tests/fixtures/e_nabavki/contracts/): the two Contracts of
  notice 16185/2026, as the recorder fetched them;
- the contract cases (tests/fixtures/e_nabavki/contract-cases/): one record per data
  quirk, copied from a backfill's snapshot log by tests/fixtures/copy_from_log.py.
  `cases.json` says what each one shows.

Tests store them under the very request that fetched them, so the pipeline reads them as
it reads the backfill's. No recorded Contract belongs to a recorded notice, so a test that
needs a Tender with Contracts relabels one (see `relabelled`).
"""

from typing import Any

from sqlalchemy import Engine

from scraper.kinds import CONTRACT_DETAIL
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.portal import FIXTURES, Exchange, load_recording
from tests.support.records import changed

_CASES = CopiedCases("contract-cases")
CASE_NAMES = _CASES.names


def case(name: str) -> Exchange:
    """The Contract detail record of one data quirk, under the request that fetched it."""
    return _CASES.exchange(name)


def recorded_contracts() -> tuple[Exchange, ...]:
    """The contracts recording's detail records: the two Contracts of notice 16185/2026."""
    recording = load_recording(FIXTURES / "contracts")
    return tuple(e for e in recording.exchanges if e.url == CONTRACT_DETAIL.url)


def every_contract() -> tuple[Exchange, ...]:
    """Every recorded Contract detail record: the cases, then the recording's."""
    return (*(case(name) for name in CASE_NAMES), *recorded_contracts())


def load(engine: Engine, *exchanges: Exchange) -> None:
    """Store the exchanges (by default every recorded Contract), then run the pipeline."""
    records.load(engine, exchanges or every_contract())


def relabelled(exchange: Exchange, notice_number: str) -> Exchange:
    """The Contract record relabelled as a Contract of the notice with this number.

    A test-only stand-in: the recordings hold no real pair of a notice and its Contract
    (the backfill went newest first, and last week's Contracts belong to older notices).
    Only the notice number changes, so the Contract keeps its own Buyer, Lots and Bidders.
    """

    def relabel(record: dict[str, Any]) -> None:
        record["DecisionNumber"] = notice_number

    return changed(exchange, relabel)
