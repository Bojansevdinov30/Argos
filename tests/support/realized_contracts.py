"""Recorded realized-Contract records, and pointing them at the Contracts the tests have.

Two sets of real, masked records (a Buyer's report of how far a Contract was realized
and paid):
- the realized-contracts recording (tests/fixtures/e_nabavki/realized-contracts/), as
  the recorder fetched it: notices 16099/2025 and 15890/2025, both undivided, realized
  and paid in full;
- the realized-contract cases (tests/fixtures/e_nabavki/realized-contract-cases/),
  copied from a backfill's snapshot log by tests/fixtures/copy_from_log.py.
  `cases.json` says what each shows. Two of them report on Contracts the contract cases
  hold: a real pair each, whose Contract record links to its report.

A test of the match by notice, Lots and Supplier takes the Contract record as it was
before its report was published (see `before_its_report`). A test that needs another pair
points a report at a Contract (see `realizing`, `linking`).
"""

import json
from typing import Any

from sqlalchemy import Engine

from scraper.kinds import REALIZED_CONTRACT_DETAIL
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.portal import FIXTURES, Exchange, load_recording
from tests.support.records import changed

_CASES = CopiedCases("realized-contract-cases")
CASE_NAMES = _CASES.names


def recorded_realized_contracts() -> tuple[Exchange, ...]:
    """The realized-contracts recording's two records."""
    recording = load_recording(FIXTURES / "realized-contracts")
    return tuple(e for e in recording.exchanges if e.url == REALIZED_CONTRACT_DETAIL.url)


def case(name: str) -> Exchange:
    """The realized-Contract record of one case, under the request that fetched it."""
    return _CASES.exchange(name)


def every_realized_contract() -> tuple[Exchange, ...]:
    """Every recorded realized-Contract record: the cases, then the recording's."""
    return (*(case(name) for name in CASE_NAMES), *recorded_realized_contracts())


def report_id(report: Exchange) -> str:
    """The report's portal id: the one the request for it names."""
    request: dict[str, str] = json.loads(report.request_body)
    return request[REALIZED_CONTRACT_DETAIL.key]


def before_its_report(contract: Exchange) -> Exchange:
    """The Contract record as fetched before its report was published: linking to none."""

    def drop_the_links(record: dict[str, Any]) -> None:
        record["NoificationRealizedContractsLinks"] = []

    return changed(contract, drop_the_links)


def linking(contract: Exchange, report: Exchange) -> Exchange:
    """The Contract record linking to this report, as the portal links a record to its
    report once the Buyer has published it. A test-only stand-in."""

    def link(record: dict[str, Any]) -> None:
        record["NoificationRealizedContractsLinks"] = [
            {
                "Tooltip": "NOTIFICATIONREALIZEDCONTRACT",
                "DocumentUrl": "PublicAccess/home.aspx#/dossie-realized-contract/"
                + report_id(report),
            }
        ]

    return changed(contract, link)


def realizing(report: Exchange, contract: Exchange) -> Exchange:
    """The report relabelled as the report on this Contract record, for the match by
    notice, Lots and Supplier to find (the record must link to no report).

    A test-only stand-in for a pair the recordings lack. What the match compares changes
    to the Contract record's: the notice number, the Supplier's name and the Lots. The
    amounts stay the report's own.
    """
    target = contract.json()

    def relabel(record: dict[str, Any]) -> None:
        record["DecisionNumber"] = target["DecisionNumber"]
        record["VendorName"] = target["Information"]["VendorName"]
        record["IsDividable"] = target["IsDividable"]
        record["Lots"] = [
            {"Number": lot["Number"], "Subject": lot["Subject"]} for lot in target["Lots"]
        ]

    return changed(report, relabel)


def load(engine: Engine, *exchanges: Exchange) -> None:
    """Store the exchanges (by default every recorded report), then run the pipeline."""
    records.load(engine, exchanges or every_realized_contract())
