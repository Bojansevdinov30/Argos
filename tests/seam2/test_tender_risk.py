"""Seam 2, a Tender's Risk Scores and Risk Indicator results, with their evidence cards.

The database is filled the way production fills it: recorded notices and Contract records
through the pipeline. No recorded Contract belongs to a recorded notice, so the tests with
Contracts relabel recorded ones (tests/support/contracts.py: `relabelled`). The expected
sentences are the written catalogue's templates (docs/indicator-catalogue.md), filled in by
hand.
"""

import hashlib
from datetime import UTC, datetime
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.contracts import case, relabelled
from tests.support.databases import rows
from tests.support.portal import RECORDING, load_recorded_notices
from tests.support.risk import FAMILIES, NO_FAMILY_DATA
from tests.support.wording import verdict_words

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, Lots 1 to 5
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
SOLE_TRADER = "9094d5a5-ff79-440b-b9d4-42d8bf25f6b3"  # A Contract record with one offer
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
NOTICE_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/"


@pytest.fixture
def recorded_tenders(database: Engine) -> Engine:
    with time_machine.travel(FETCHED_AT, tick=False):
        load_recorded_notices(database)
    return database


def load_contracts(engine: Engine, *exchanges: Any) -> None:
    with time_machine.travel(FETCHED_AT, tick=False):
        contracts.load(engine, *exchanges)


def families(tender: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_family = {}
    for item in tender["risk_scores"]["families"]:
        by_family[item.pop("family")] = item
    return by_family


def card(tender: dict[str, Any], subject_key: str) -> dict[str, Any]:
    [found] = [item for item in tender["indicator_results"] if item["subject_key"] == subject_key]
    assert isinstance(found, dict)
    return found


def test_a_tender_without_data_shows_every_family_and_the_composite_as_no_data(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    [(run_id,)] = rows(recorded_tenders, "select max(id) from pipeline_run")
    assert list(families(tender)) == FAMILIES
    assert tender["risk_scores"] == {
        "families": [NO_FAMILY_DATA] * 5,
        "composite": NO_FAMILY_DATA,
        "weights_version": 1,
        "run_id": run_id,
    }


def test_a_tender_has_its_family_scores_and_the_composite_with_their_coverage(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    load_contracts(
        recorded_tenders,
        *(relabelled(record, "21617/2026") for record in contracts.recorded_contracts()),
    )

    tender = signed_in.get(f"/api/tenders/{X_RAY_SUPPLIES}").json()

    # Lots 1-3 with one offer each, Lots 4 and 5 without a Contract record. Its two
    # Contracts have no data for large_annex_increase (no Annexes fetched): coverage 0.
    assert families(tender) == {
        **dict.fromkeys(FAMILIES[:4], NO_FAMILY_DATA),
        "procedural_abuse": {"score": 100.0, "coverage": pytest.approx(0.3)},
    }
    assert tender["risk_scores"]["composite"] == {
        "score": 100.0,
        "coverage": pytest.approx(0.06),
    }
    contract_ids = sorted(record.json()["Id"] for record in contracts.recorded_contracts())
    assert [item["subject_key"] for item in tender["indicator_results"]] == [
        *(f"21617/2026:{lot}" for lot in range(1, 6)),
        *contract_ids,
    ]
    assert [item["state"] for item in tender["indicator_results"]] == [
        "triggered",
        "triggered",
        "triggered",
        "no_data",
        "no_data",
        "no_data",
        "no_data",
    ]


def test_a_triggered_result_has_a_complete_evidence_card(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    relabelled_record = relabelled(case("sole-trader"), "21618/2026")
    load_contracts(recorded_tenders, relabelled_record)
    [(lot_subject, snapshot_id)] = rows(
        recorded_tenders,
        "select a.subject, c.snapshot_id from award a join contract c on c.id = a.contract_id",
    )
    [(run_id,)] = rows(recorded_tenders, "select max(id) from pipeline_run")
    source = {
        "portal_url": f"{CONTRACT_PAGE}{SOLE_TRADER}",
        "snapshot_id": snapshot_id,
        "fetched_at": "2026-12-11T21:30:00Z",
        "content_hash": hashlib.sha256(relabelled_record.content).hexdigest(),
    }

    found = card(signed_in.get(f"/api/tenders/{COMPUTERS}").json(), "21618/2026:1")

    published_at = found["contracts"][0].pop("published_at")
    assert found == {
        "indicator_id": "single_offer",
        "indicator_name": {"mk": "Само една понуда", "en": "Single offer", "sq": None},
        "family": "procedural_abuse",
        "catalogue_version": 1,
        "run_id": run_id,
        "level": "lot",
        "subject_key": "21618/2026:1",
        "state": "triggered",
        "coverage": "data",
        "no_data_reason": None,
        "value": 1.0,
        "is_absolute": True,
        "sentence": {
            "mk": "Индикатор за ризик за преглед: за дел 1 („"
            f"{lot_subject}“) од тендерот со број на оглас 21618/2026 е поднесена само една"
            " понуда. Тоа е повод за преглед, а не заклучок.",
            "en": f"Risk Indicator for review: Lot 1 (“{lot_subject}”) of the Tender with notice"
            " number 21618/2026 received only one offer. This is a prompt for review, not a"
            " conclusion.",
            "sq": None,
        },
        "source": source,
        "parameters": {
            "excluded_procedure_types": ["ProcedureForTalkingWithoutPreviousAnnouncement"]
        },
        "notice_number": "21618/2026",
        "lot_number": 1,
        "lot_subject": lot_subject,
        "offer_count": 1,
        "tender_id": COMPUTERS,
        "procedure_type": "LowEstimatedValueProcedure",
        "offers_are_unit_prices": False,
        "contracts": [
            {
                "contract_id": SOLE_TRADER,
                "supplier_id": "7075839",
                "is_framework_agreement": False,
                "number_of_offers": 1,
                "source": source,
            }
        ],
    }
    assert datetime.fromisoformat(published_at).tzinfo == UTC


def test_a_result_without_data_says_why_and_points_at_the_tenders_page(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    found = card(signed_in.get(f"/api/tenders/{COMPUTERS}").json(), "21618/2026:1")

    assert (found["state"], found["coverage"], found["no_data_reason"], found["value"]) == (
        "no_data",
        "no_data",
        "no_contract_record",
        None,
    )
    assert found["sentence"] == {
        "mk": "Индикатор за ризик „Само една понуда“: Argos нема доволно податоци. Argos сѐ"
        " уште нема договор за овој дел, па не го знае бројот на понуди.",
        "en": "Risk Indicator “Single offer”: Argos does not have enough data. Argos has no"
        " Contract record for this Lot yet, so it doesn't know its number of offers.",
        "sq": None,
    }
    assert found["source"] == {
        "portal_url": f"{NOTICE_PAGE}{COMPUTERS}/14",
        "snapshot_id": rows(
            recorded_tenders, "select snapshot_id from tender where id = :id", id=COMPUTERS
        )[0][0],
        "fetched_at": "2026-12-11T21:30:00Z",
        "content_hash": hashlib.sha256(RECORDING.notice("21618/2026").content).hexdigest(),
    }
    assert found["contracts"] == []


def test_a_result_that_is_not_triggered_says_so_without_a_verdict(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    load_contracts(
        recorded_tenders, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026")
    )

    found = card(signed_in.get(f"/api/tenders/{COMPUTERS}").json(), "21618/2026:1")

    assert (found["state"], found["coverage"], found["value"]) == ("not_triggered", "data", 2.0)
    assert found["sentence"] == {
        "mk": "Индикатор за ризик „Само една понуда“: не е означен според податоците што ги"
        " има Argos.",
        "en": "Risk Indicator “Single offer”: not marked, on the data Argos has.",
        "sq": None,
    }


def test_a_tender_with_indicator_results_uses_no_verdict_word(
    recorded_tenders: Engine, signed_in: TestClient
) -> None:
    load_contracts(
        recorded_tenders,
        relabelled(case("sole-trader"), "21618/2026"),
        *(relabelled(record, "21617/2026") for record in contracts.recorded_contracts()),
    )

    for tender_id in (COMPUTERS, X_RAY_SUPPLIES):
        response = signed_in.get(f"/api/tenders/{tender_id}")
        assert response.json()["indicator_results"]
        assert verdict_words(response.text) == []
