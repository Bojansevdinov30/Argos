"""Copy chosen records from a snapshot log into masked fixtures, one folder per set of cases.

Run it deliberately, by hand, when a test needs a real record of a case the
recordings lack:

    uv run python -m tests.fixtures.copy_from_log [SET ...]

With no set named it copies every set in SETS. It reads the records from the snapshot
log DATABASE_URL names (an earlier backfill fetched them there), as the pipeline reads
it: the latest response to each request, with the bodies kept in the local snapshot
store (ADR-0005). So it sends nothing to the portal and writes nothing to that database.
It masks them exactly as the recorder does, refuses to write a file in which a personal
value survived, and rewrites tests/fixtures/e_nabavki/<set>/ with one file per case and
a `cases.json` that says what each case shows.

A set of detail records keeps each record whole, under the request that fetched it. A
set of list rows (for the kinds fetched from their lists alone) keeps the one row, with
the request of the list page it was on. Contracts and Direct Purchases share one list
URL; a row is found by its Id, which is the row's own, so on the page of its own list.
"""

import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from db import database_url, open_engine
from db.schema import snapshot
from scraper import snapshot_log
from scraper.kinds import (
    ANNEX_DETAIL,
    CANCELLATIONS,
    CONTRACT_DETAIL,
    DIRECT_PURCHASES,
    NOTICE_DETAIL,
    REALIZED_CONTRACT_DETAIL,
    Detail,
)
from scraper.portal import SOURCE, RawResponse
from tests.fixtures.record_e_nabavki import _check_masked, _write_json, mask

FIXTURES = Path(__file__).parent / "e_nabavki"


@dataclass(frozen=True)
class Copy:
    """A copied record: the response it came from, and the JSON to keep of it."""

    response: RawResponse
    kept: Any


@dataclass(frozen=True)
class CaseSet:
    """Records of one kind, each chosen for a case the pipeline must handle."""

    url: str  # Of the detail records, or of the list pages the rows are on
    detail: Detail | None  # How the detail records were asked for; None for list rows
    # Name: (the record's id, the case it shows). From the backfill of 1-7 December 2026
    # and the probes of the days after it.
    cases: dict[str, tuple[str, str]]

    def copy(self, connection: Connection, record_id: str) -> Copy:
        """The case's record, from the latest response to the request that fetched it."""
        if self.detail is None:
            return _list_row(connection, self.url, record_id)
        request_body = self.detail.request(record_id).body
        for response in _latest_responses(connection, self.url):
            if response.request_body == request_body:
                return Copy(response, json.loads(response.content))
        raise LookupError(f"No current response of {self.url} answers {request_body}")


SETS = {
    "contract-cases": CaseSet(
        CONTRACT_DETAIL.url,
        CONTRACT_DETAIL,
        {
            "awarded-the-higher-of-two-offers": (
                "f6da7475-ffaa-4ced-8087-be6ca37cb55e",
                "Two offers; the awarded value matches the higher one, so the lower one lost.",
            ),
            "awarded-the-lower-of-two-offers": (
                "88819407-5c35-4e82-a00d-5c05e0eb1559",
                "Two offers; the awarded value matches the lower one.",
            ),
            "awarded-value-matches-no-offer": (
                "7bc9a0af-c15e-45b6-9a1e-7db2c8a92dd0",
                "Two offers; the awarded value matches neither, so no Offer can be attributed.",
            ),
            "unit-prices": (
                "e956a126-7522-427c-9746-fcc5caac1e15",
                "Electricity: the Lot's highest and lowest offer are prices per kWh.",
            ),
            "group-bid-with-a-foreign-bidder": (
                "1b526277-da8b-4ba5-b966-c2c7395f4a00",
                "A joint Offer of three members; one Bidder is foreign, without a 7-digit ЕМБС.",
            ),
            "subcontractor": (
                "9f4731b6-1460-4469-a857-5cefa7dea730",
                "The Supplier named a subcontractor.",
            ),
            "several-lots": (
                "c7d6db2c-ff36-450d-93b3-f362cc8b9462",
                "A Contract covering three Lots of a divided Tender; its Bidders span the notice. "
                "One Bidder (ЕМБС 5774969) spells its name with ДООЕЛ here.",
            ),
            "another-spelling": (
                "5e26ca48-e2cc-423e-bc43-3d46a6f46e87",
                "The same company (ЕМБС 5774969) as Supplier, spelled with ДОО.",
            ),
            "sole-trader": (
                "9094d5a5-ff79-440b-b9d4-42d8bf25f6b3",
                "The Supplier is a Sole Trader (трговец поединец).",
            ),
            "framework-agreement": (
                "488c8fee-62e8-4337-b02b-dda5fa528bb2",
                "A framework agreement with one offer: its value is the agreement's ceiling.",
            ),
            "realized-in-part": (
                "fe185fa9-2bce-4137-a6d3-86c8e211af8d",
                "One of the twelve Contracts of notice 18487/2026 (Lots 8, 14, 18, 19 and 22-25), "
                "whose realization realized-contract-cases/realized-in-part reports.",
            ),
            "same-notice-other-lots": (
                "86600f00-fd11-4904-a634-f6dc0497fe64",
                "Another Contract of notice 18487/2026, for Lots 26 and 27, with another Supplier.",
            ),
            "realized-in-full": (
                "ad82ff5d-6cc1-421f-9c61-07679c42eafe",
                "The one Contract of notice 18741/2026, undivided, whose realization "
                "realized-contract-cases/realized-in-full reports.",
            ),
        },
    ),
    "annex-cases": CaseSet(
        ANNEX_DETAIL.url,
        ANNEX_DETAIL,
        {
            "duration-with-dates": (
                "ee742ff4-c766-42a3-a998-9eb80cf4519a",
                "Raises the value by 20% and sets the whole new duration: 15 months, from the day "
                "the Contract was signed (10.12.2025) to 10.03.2027.",
            ),
            "duration-in-days": (
                "ad116750-f057-46ed-96ad-c0883c37ada6",
                "Changes only the duration, given in days alone: 442.",
            ),
            "extension-only": (
                "3d62bbf5-d543-49f0-b984-bb6162b15845",
                "Changes only the duration, but states just the extension: 1 month (30 days), "
                "from 20.11.2026 to 20.12.2026, for a Contract signed on 12.05.2026.",
            ),
        },
    ),
    "realized-contract-cases": CaseSet(
        REALIZED_CONTRACT_DETAIL.url,
        REALIZED_CONTRACT_DETAIL,
        {
            "realized-in-part": (
                "805a6b25-cfa5-44ab-bd22-e88069519359",
                "Notice 18487/2026, Lots 8, 14, 18, 19 and 22-25: realized in part (23,391 of "
                "84,193), and less paid (3,621). Its Contract is contract-cases/realized-in-part.",
            ),
            "realized-in-full": (
                "badc49a1-8a3f-4695-8d1e-b5574f2d4291",
                "Notice 18741/2026, undivided: realized and paid in full. Its Contract is "
                "contract-cases/realized-in-full.",
            ),
            "not-realized": (
                "3c67a894-ff08-4d08-9579-6e0f216541bf",
                "Notice 19064/2025, Lot 111: not realized, nothing paid.",
            ),
        },
    ),
    "cancellation-cases": CaseSet(
        CANCELLATIONS.list_url,
        None,
        {
            "some-lots": (
                "f4894a06-d55c-4a45-add2-b51900e84627",
                "Notice 18217/2026, divided: some of its Lots cancelled, for want of any "
                "acceptable offer. The row doesn't say which Lots.",
            ),
            "whole-tender": (
                "f96140b3-a126-42c8-8912-b51d0106623a",
                "Notice 21453/2026, cancelled as a whole on 11.12.2026, for want of any "
                "acceptable offer. Its notice is notice-cases/cancelled: a real pair.",
            ),
        },
    ),
    "notice-cases": CaseSet(
        NOTICE_DETAIL.url,
        NOTICE_DETAIL,
        {
            "cancelled": (
                "0a355344-0323-409a-bffd-0d994c84c32b",
                "Notice 21453/2026, fetched after its cancellation: its CancellationDocuments "
                "link to it (cancellation-cases/whole-tender).",
            ),
        },
    ),
    "direct-purchase-cases": CaseSet(
        DIRECT_PURCHASES.list_url,
        None,
        {
            "buyer-of-a-contract": (
                "8522c089-6ffb-4879-91dc-429c0ebf0ae9",
                "Goods (ampoules), 5,670 on 19.11.2026, by the Buyer of"
                " contract-cases/unit-prices, from ЕМБС 5389917, a Bidder in"
                " contract-cases/realized-in-part.",
            ),
            "services": (
                "69b50a77-7a33-4752-94a2-1caf0a37628c",
                "Services (plane tickets), 43,400 on 12.11.2026, by the same Buyer.",
            ),
            "same-supplier-first": (
                "24de3987-b53d-4dda-8c6e-6a2498a21748",
                "Goods, 2,016 on 04.11.2026, by the same Buyer, from ЕМБС 6417078.",
            ),
            "same-supplier-again": (
                "2a03f4b5-a38d-4008-9352-c04ceae13f4e",
                "Goods, 12,350 on 23.11.2026, by the same Buyer, from ЕМБС 6417078 again.",
            ),
            "supplier-of-a-contract": (
                "afb74ca4-8283-4ddf-9c03-f3be06868c23",
                "Services, 18,800 on 02.11.2026, from ЕМБС 4057643 (МАКПЕТРОЛ), the Supplier of "
                "contract-cases/awarded-the-lower-of-two-offers.",
            ),
            "special-services": (
                "15456646-a809-4301-a368-0fa1e91f0831",
                "Hotel and catering services (EvidenceItemType 5, TypeOfProcedure 20), 2,500 on "
                "26.08.2026: the row names its category of special services.",
            ),
            "no-embs": (
                "f241352a-260f-4005-a711-06fcbc279052",
                "Services, 4,255 on 28.09.2026: the row gives no ЕМБС for its Supplier.",
            ),
            "earlier-year": (
                "c93112fa-ecd5-49d8-aa85-14a614c903b9",
                "Goods, 2,260 on 04.11.2025, reported in December 2026, by ЈП ЕКО СТРУГА, a Buyer "
                "no recorded notice or Contract names, from ЕМБС 5533864.",
            ),
            "earlier-year-services": (
                "2d9d59f9-6ce6-4fd2-b70c-021eb61b0b08",
                "Services (postal), 14,718 on 23.12.2025, by ЈП ЕКО СТРУГА.",
            ),
            "this-year": (
                "8b80535a-eef3-490e-a509-6963b0d5025d",
                "Goods, 16,575 on 24.08.2026, by ЈП ЕКО СТРУГА, from ЕМБС 5533864 again.",
            ),
            "works": (
                "0ca67a0d-c8d7-4ce2-9c8e-6fb1ffa833d0",
                "Works (a repair), 4,720 on 01.02.2025.",
            ),
            "call-off-by-the-buyer-of-a-contract": (
                "16983d4c-bd62-4a84-8b10-a163a4b22262",
                "A Contract concluded under the framework agreement of notice 08817/2026"
                " (EvidenceItemType 4), Goods, 3,495,290.98 on 10.11.2026, from ЕМБС 6717110,"
                " by Општина Аеродром, the Buyer of contract-cases/framework-agreement (another"
                " agreement).",
            ),
            "call-off-from-the-supplier-of-a-contract": (
                "61c5066a-6b4c-4e04-901a-22f2463f7fc4",
                "A Contract concluded under the framework agreement of notice 17450/2026, Goods,"
                " 30,000 on 27.11.2026, by Општина Конче, from ЕМБС 4057643, the Supplier of"
                " contract-cases/awarded-the-lower-of-two-offers.",
            ),
            "call-off-without-its-agreement": (
                "50681671-2d87-4759-a2ea-a7bad11979e0",
                "A Contract concluded under the framework agreement of notice 16273/2026, whose"
                " Contract record no fixture has: Goods, 516,130.90 on 16.11.2026, from ЕМБС"
                " 5283965, by the hospital of the recorded notices 21617/2026 and 21618/2026.",
            ),
        },
    ),
}


def main(names: list[str]) -> None:
    with open_engine(database_url()) as engine, engine.connect() as connection:
        for name in names or list(SETS):
            _copy_set(connection, name, SETS[name])


def _copy_set(connection: Connection, name: str, case_set: CaseSet) -> None:
    folder = FIXTURES / name
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        old.unlink()
    index = {}
    for case_name, (record_id, case) in case_set.cases.items():
        copied = case_set.copy(connection, record_id)
        kept = mask(copied.kept)
        _check_masked(copied.response, kept)
        _write_json(folder / f"{case_name}.json", kept)
        index[case_name] = {
            "record_id": record_id,
            "case": case,
            "request_body": copied.response.request_body,
        }
        print(f"Copied {name}/{case_name}")
    _write_json(
        folder / "cases.json",
        {"copied_on": date.today().isoformat(), "url": case_set.url, "cases": index},
    )


def _list_row(connection: Connection, url: str, record_id: str) -> Copy:
    """The row with this id, from the latest list page of the URL that has it."""
    for page in reversed(list(_latest_responses(connection, url))):
        for row in json.loads(page.content).get("data") or []:
            if row.get("Id") == record_id:
                return Copy(page, row)
    raise LookupError(f"No current list page of {url} has a row with Id {record_id}")


def _latest_responses(connection: Connection, url: str) -> Iterator[RawResponse]:
    """The latest response to each request made to the URL, oldest first, as
    `snapshot_log.current` reads them: bodies kept in the local snapshot store included."""
    requests = {
        row.id: (row.request_body, row.fetched_at)
        for row in connection.execute(
            select(snapshot.c.id, snapshot.c.request_body, snapshot.c.fetched_at).where(
                snapshot.c.source == SOURCE, snapshot.c.url == url
            )
        )
    }
    for entry in snapshot_log.current(connection, SOURCE, url):
        request_body, fetched_at = requests[entry.id]
        yield RawResponse(SOURCE, url, request_body, fetched_at, entry.content)


if __name__ == "__main__":
    main(sys.argv[1:])
