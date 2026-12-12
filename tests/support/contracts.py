"""Recorded Contract detail records, and putting them in the snapshot log for the pipeline.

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

import copy
import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine

import pipeline
from scraper import snapshot_log
from scraper.kinds import CONTRACT_DETAIL
from scraper.portal import SOURCE, RawResponse
from tests.support.portal import FIXTURES, Exchange, load_recording

CASES_DIRECTORY = FIXTURES / "contract-cases"
_CASES_INDEX = json.loads((CASES_DIRECTORY / "cases.json").read_text(encoding="utf-8"))
CASE_NAMES = tuple(_CASES_INDEX["cases"])


def case(name: str) -> Exchange:
    """The Contract detail record of one data quirk, under the request that fetched it."""
    return Exchange(
        _CASES_INDEX["url"],
        _CASES_INDEX["cases"][name]["request_body"],
        (CASES_DIRECTORY / f"{name}.json").read_bytes(),
    )


def recorded_contracts() -> tuple[Exchange, ...]:
    """The contracts recording's detail records: the two Contracts of notice 16185/2026."""
    recording = load_recording(FIXTURES / "contracts")
    return tuple(e for e in recording.exchanges if e.url == CONTRACT_DETAIL.url)


def every_contract() -> tuple[Exchange, ...]:
    """Every recorded Contract detail record: the cases, then the recording's."""
    return (*(case(name) for name in CASE_NAMES), *recorded_contracts())


def record(
    engine: Engine, exchanges: Iterable[Exchange], fetched_at: datetime | None = None
) -> None:
    """Store the exchanges in the snapshot log, as fetched responses to their requests."""
    moment = fetched_at or datetime.now(UTC)
    with engine.begin() as connection:
        snapshot_log.record_many(
            connection,
            [RawResponse(SOURCE, e.url, e.request_body, moment, e.content) for e in exchanges],
        )


def load(engine: Engine, *exchanges: Exchange) -> None:
    """Store the exchanges (by default every recorded Contract), then run the pipeline."""
    record(engine, exchanges or every_contract())
    pipeline.run(engine)


def changed(exchange: Exchange, change: Callable[[dict[str, Any]], None]) -> Exchange:
    """The exchange with its record changed by `change`: a later response to its request."""
    body = copy.deepcopy(exchange.json())
    change(body)
    return Exchange(
        exchange.url, exchange.request_body, json.dumps(body, ensure_ascii=False).encode()
    )


def relabelled(exchange: Exchange, notice_number: str) -> Exchange:
    """The Contract record relabelled as a Contract of the notice with this number.

    A test-only stand-in: the recordings hold no real pair of a notice and its Contract
    (the backfill went newest first, and last week's Contracts belong to older notices).
    Only the notice number changes, so the Contract keeps its own Buyer, Lots and Bidders.
    """

    def relabel(record: dict[str, Any]) -> None:
        record["DecisionNumber"] = notice_number

    return changed(exchange, relabel)
