"""Copy chosen Contract detail records from a snapshot log into masked fixtures.

Run it deliberately, by hand, when a test needs a real record of a case the
recordings lack:

    uv run python -m tests.fixtures.copy_from_log

It reads the records listed in CASES from the snapshot log DATABASE_URL names (they
were fetched there by an earlier backfill), so it sends nothing to the portal. It
masks them exactly as the recorder does, refuses to write a file in which a personal
value survived, and rewrites tests/fixtures/e_nabavki/contract-cases/.
"""

import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from db import database_url, open_engine
from db.schema import snapshot
from scraper.kinds import CONTRACT_DETAIL
from scraper.portal import SOURCE, RawResponse
from tests.fixtures.record_e_nabavki import _check_masked, _write_json, mask

FOLDER = Path(__file__).parent / "e_nabavki" / "contract-cases"
# Name: (the Contract detail's entity id, the case it shows). All from 1-7 December 2026.
CASES = {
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
        "A group bid of three members; one Bidder is foreign, without a 7-digit ЕМБС.",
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
}


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.glob("*.json"):
        old.unlink()
    index = {}
    with open_engine(database_url()) as engine, engine.connect() as connection:
        for name, (entity_id, case) in CASES.items():
            request = CONTRACT_DETAIL.request(entity_id)
            row = connection.execute(
                select(snapshot.c.fetched_at, snapshot.c.content)
                .where(snapshot.c.url == request.url, snapshot.c.request_body == request.body)
                .order_by(snapshot.c.id.desc())
                .limit(1)
            ).one()
            response = RawResponse(
                SOURCE, request.url, request.body, row.fetched_at, bytes(row.content)
            )
            body = mask(json.loads(response.content))
            _check_masked(response, body)
            _write_json(FOLDER / f"{name}.json", body)
            index[name] = {"entity_id": entity_id, "case": case, "request_body": request.body}
            print(f"Copied {name}")
    _write_json(
        FOLDER / "cases.json",
        {"copied_on": date.today().isoformat(), "url": CONTRACT_DETAIL.url, "cases": index},
    )


if __name__ == "__main__":
    main()
