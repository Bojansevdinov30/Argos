"""Seam 2, the generated signals in the API (docs/indicator-catalogue.md, "Generated
signals"): a Tender with generated signals has a score in every Scheme Family, and each
generated card names itself generated, in its name, its sentence and its evidence.
"""

from datetime import UTC, datetime
from typing import Any

import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

import pipeline
from pipeline import generated
from pipeline.catalogue import GENERATED
from tests.support import contracts
from tests.support.contracts import relabelled
from tests.support.portal import load_recorded_notices
from tests.support.wording import verdict_words

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, Lots 1 to 5


def tender_with_generated_signals(database: Engine, client: TestClient) -> dict[str, Any]:
    with time_machine.travel(FETCHED_AT, tick=False):
        load_recorded_notices(database)
        contracts.load(
            database,
            *(relabelled(record, "21617/2026") for record in contracts.recorded_contracts()),
        )
    with database.begin() as connection:
        generated.generate(connection)
    pipeline.rescore(database)
    tender = client.get(f"/api/tenders/{X_RAY_SUPPLIES}").json()
    assert isinstance(tender, dict)
    return tender


def test_a_tender_with_generated_signals_has_a_score_in_every_family(
    database: Engine, client: TestClient
) -> None:
    tender = tender_with_generated_signals(database, client)

    scores = {item["family"]: item for item in tender["risk_scores"]["families"]}
    assert all(item["score"] is not None for item in scores.values()), scores
    assert tender["risk_scores"]["composite"]["score"] is not None


def test_each_generated_card_says_it_is_generated(database: Engine, client: TestClient) -> None:
    tender = tender_with_generated_signals(database, client)

    ids = {indicator.id for indicator in GENERATED}
    cards = [card for card in tender["indicator_results"] if card["indicator_id"] in ids]
    assert cards
    for card in cards:
        assert card["generated"] is True
        assert card["indicator_name"]["en"].endswith("(generated)")
        assert card["indicator_name"]["mk"].endswith("(генерирано)")
        if card["state"] == "triggered":
            assert "on generated demo data" in card["sentence"]["en"]
            assert "генерирани демо податоци" in card["sentence"]["mk"]
        assert verdict_words(card["sentence"]["en"]) == []
        assert card["source"]["portal_url"].startswith("https://e-nabavki.gov.mk/")
