"""Recorded Contract detail records, and loading them for the pipeline.

Two sets of real, masked records (the portal's notification of a concluded contract):
- the contracts recording (tests/fixtures/e_nabavki/contracts/): the two Contracts of
  notice 16185/2026, as the recorder fetched them;
- the contract cases (tests/fixtures/e_nabavki/contract-cases/): one record per data
  quirk, copied from a backfill's snapshot log by tests/fixtures/copy_from_log.py.
  `cases.json` says what each one shows.

Tests store them under the very request that fetched them, so the pipeline reads them as
it reads the backfill's. No recorded Contract belongs to a recorded notice, so a test that
needs a Tender with Contracts relabels one (see `relabelled`), and a test that needs one
Buyer and Supplier with Contracts in several Tenders copies one (see `in_another_tender`).
"""

from typing import Any

from sqlalchemy import Engine

from scraper.kinds import CONTRACT_DETAIL
from tests.support import records
from tests.support.cases import CopiedCases
from tests.support.databases import rows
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


def in_another_tender(exchange: Exchange, contract_id: str, notice_number: str) -> Exchange:
    """The Contract record copied as the record of another Contract, with this id, between
    the same Buyer and Supplier, in the Tender with this notice number.

    A test-only stand-in: the recordings hold no Buyer–Supplier pair with Contracts in
    several Tenders. Only the record's id (and so the request that fetched it) and the
    notice number change, so the copy keeps its Buyer, Supplier, Lots, offers and dates.
    Give each copy an id of its own: a copy under the same request would be a later
    response to it, and replace the record it was copied from.
    """

    def copy(record: dict[str, Any]) -> None:
        record["Id"] = contract_id
        record["DecisionNumber"] = notice_number

    copied = changed(exchange, copy)
    return Exchange(copied.url, CONTRACT_DETAIL.request(contract_id).body, copied.content)


def made_up_id(number: int) -> str:
    """An id for a test-only copy of a Contract record (`in_another_tender`)."""
    return f"00000000-0000-4000-8000-{number:012d}"


def in_tenders(exchange: Exchange, count: int) -> list[Exchange]:
    """The record, and copies of it in further Tenders of the same Buyer and Supplier
    (notices 90002/2026, 90003/2026, ...): `count` records in all."""
    return [
        exchange,
        *(
            in_another_tender(exchange, made_up_id(number), f"9000{number}/2026")
            for number in range(2, count + 1)
        ),
    ]


def with_lots(exchange: Exchange, numbers: list[int]) -> Exchange:
    """The record of a divided Tender's Contract, covering only these of its Lots.

    A test-only stand-in, with `in_another_tender`, for several Contracts of one Tender
    between the same Buyer and Supplier, each for other Lots. The Lots keep their own
    numbers of offers.
    """

    def keep(record: dict[str, Any]) -> None:
        record["Lots"] = [lot for lot in record["Lots"] if lot["Number"] in numbers]

    return changed(exchange, keep)


def undivided_with_one_offer() -> Exchange:
    """another-spelling: notice 18085/2026, undivided, one offer, published on 07.12.2026
    and signed on 24.11.2026; its Supplier has the ЕМБС 5774969."""
    return case("another-spelling")


def without_a_number(record: dict[str, Any]) -> None:
    """Remove the Supplier's ЕМБС: it is keyed `n-` and its name, as a party could be."""
    record["Information"]["VendorEmb"] = None


def buyer_of(engine: Engine, contract_id: str) -> str:
    """The Buyer of the Contract with this id."""
    [(buyer_id,)] = rows(engine, "select buyer_id from contract where id = :id", id=contract_id)
    assert isinstance(buyer_id, str)
    return buyer_id
