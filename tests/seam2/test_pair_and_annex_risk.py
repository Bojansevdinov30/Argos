"""Seam 2, the Risk Scores and evidence cards of large_annex_increase and
repeated_single_bidder in the Tender, Supplier and Buyer responses.

The database is filled the way production fills it: recorded records through the pipeline,
and the `backfill_window` rows a backfill writes. The test-only stand-ins are those of
seam 1: an Annex pointed at a recorded Contract (`annexing`), a Contract record relabelled
onto a recorded notice (`relabelled`), and a record copied into further Tenders of the same
Buyer and Supplier (`in_tenders`). The expected sentences are the written catalogue's
templates (docs/indicator-catalogue.md), filled in by hand.
"""

import hashlib
from datetime import UTC, datetime
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import annexes, contracts, records
from tests.support.annexes import annexing
from tests.support.backfill_windows import SIX_WEEKS, fetched_completely
from tests.support.contracts import (
    buyer_of,
    in_tenders,
    made_up_id,
    relabelled,
    undivided_with_one_offer,
    without_a_number,
)
from tests.support.databases import rows
from tests.support.portal import Exchange, load_recorded_notices
from tests.support.records import changed
from tests.support.risk import FAMILIES, NO_FAMILY_DATA
from tests.support.wording import verdict_words

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
SOLE_TRADER = "9094d5a5-ff79-440b-b9d4-42d8bf25f6b3"  # Its Contract record, relabelled
TWENTY_PERCENT = "ee742ff4-c766-42a3-a998-9eb80cf4519a"  # duration-with-dates: +20%
SUPPLIER = "5774969"  # another-spelling's Supplier
FIRST = "5e26ca48-e2cc-423e-bc43-3d46a6f46e87"  # another-spelling, notice 18085/2026
SECOND, THIRD = made_up_id(2), made_up_id(3)  # Its copies, in 90002/2026 and 90003/2026
ANNEX_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-accp-change-contract/"
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
PAIR_NAME = {
    "mk": "Ист единствен понудувач кај ист договорен орган",
    "en": "Repeated single Bidder at one Buyer",
    "sq": None,
}
PAIR_PARAMETERS = {"min_tenders": 3, "window_months": 24}


def load(engine: Engine, *exchanges: Any) -> None:
    with time_machine.travel(FETCHED_AT, tick=False):
        records.load(engine, exchanges)


def snapshot_proof(engine: Engine, table: str, row_id: str, content: bytes) -> dict[str, Any]:
    [(snapshot_id,)] = rows(engine, f"select snapshot_id from {table} where id = :id", id=row_id)
    return {
        "snapshot_id": snapshot_id,
        "fetched_at": "2026-12-11T21:30:00Z",
        "content_hash": hashlib.sha256(content).hexdigest(),
    }


def contract_source(engine: Engine, contract_id: str, record: Exchange) -> dict[str, Any]:
    return {
        "portal_url": f"{CONTRACT_PAGE}{contract_id}",
        **snapshot_proof(engine, "contract", contract_id, record.content),
    }


@pytest.fixture
def annexed_tender(database: Engine) -> tuple[Engine, Any, Any]:
    """Notice 21618/2026 with one Contract, whose one Annex raised its value by 20%."""
    contract = relabelled(contracts.case("sole-trader"), "21618/2026")
    annex = annexing(annexes.case("duration-with-dates"), contract)
    fetched_completely(database, "contracts", *SIX_WEEKS)
    with time_machine.travel(FETCHED_AT, tick=False):
        load_recorded_notices(database)
    load(database, contract, annex)
    return database, contract, annex


@pytest.fixture
def repeated_pair(database: Engine) -> Engine:
    """One Buyer and Supplier with single-offer Contracts in three Tenders."""
    fetched_completely(database, "contracts", *SIX_WEEKS)
    load(database, *in_tenders(undivided_with_one_offer(), 3))
    return database


def card(cards: list[dict[str, Any]], indicator_id: str) -> dict[str, Any]:
    [found] = [item for item in cards if item["indicator_id"] == indicator_id]
    assert isinstance(found, dict)
    return found


def by_family(scores: dict[str, Any]) -> dict[str, Any]:
    return {item.pop("family"): item for item in scores["families"]}


def test_a_tender_shows_the_annex_result_of_its_contract_with_a_complete_evidence_card(
    annexed_tender: tuple[Engine, Any, Any], signed_in: TestClient
) -> None:
    database, _, annex = annexed_tender
    [(contract_number, legal_grounds)] = rows(
        database,
        "select c.contract_number, a.legal_grounds from contract c join annex a"
        " on a.contract_id = c.id",
    )
    [(run_id,)] = rows(database, "select max(id) from pipeline_run")
    source = {
        "portal_url": f"{ANNEX_PAGE}{TWENTY_PERCENT}",
        **snapshot_proof(database, "annex", TWENTY_PERCENT, annex.content),
    }

    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    found = card(tender["indicator_results"], "large_annex_increase")
    [listed] = found.pop("annexes")
    assert datetime.fromisoformat(listed.pop("published_at")).tzinfo == UTC
    assert listed == {
        "annex_id": TWENTY_PERCENT,
        "old_value_with_vat": 708000.0,
        "new_value_with_vat": 849600.0,
        "value_increase_percent": 20.0,
        "legal_grounds": legal_grounds,
        "source": source,
    }
    assert found == {
        "indicator_id": "large_annex_increase",
        "indicator_name": {
            "mk": "Големо зголемување на вредноста со анекси",
            "en": "Large Annex value increase",
            "sq": None,
        },
        "family": "procedural_abuse",
        "catalogue_version": 1,
        "run_id": run_id,
        "level": "contract",
        "subject_key": SOLE_TRADER,
        "state": "triggered",
        "coverage": "data",
        "no_data_reason": None,
        "value": 20.0,
        "is_absolute": True,
        "sentence": {
            "mk": "Индикатор за ризик за преглед: по анексите, вредноста на договорот"
            f" {contract_number} од тендерот со број на оглас 21618/2026 е за 20,00% повисока,"
            " од 708.000,00 на 849.600,00 денари со ДДВ. Argos го означува секое зголемување"
            " од 20,00% или повеќе. Тоа е повод за преглед, а не заклучок.",
            "en": "Risk Indicator for review: after its Annexes, the value of Contract"
            f" {contract_number} of the Tender with notice number 21618/2026 is 20.00% higher,"
            " from 708,000.00 to 849,600.00 denars with VAT. Argos marks an increase of 20.00%"
            " or more. This is a prompt for review, not a conclusion.",
            "sq": None,
        },
        "source": source,
        "parameters": {"min_increase_percent": 20.0},
        "contract_id": SOLE_TRADER,
        "contract_label": contract_number,
        "notice_number": "21618/2026",
        "tender_id": COMPUTERS,
        "is_framework_agreement": False,
        "contract_value_with_vat": 236000.0,
        "value_before": 708000.0,
        "value_now": 849600.0,
        "increase_percent": 20.0,
        "largest_single_increase_percent": 20.0,
        "annex_count": 1,
        "annexes_fetched_through": None,
    }
    assert "reason" not in listed
    # Both indicators of Procedural Abuse count for the Tender: one offer, and the Annex.
    assert by_family(tender["risk_scores"])["procedural_abuse"] == {"score": 100.0, "coverage": 1.0}


def test_a_tender_shows_its_pairs_results_apart_from_those_that_count_for_it(
    annexed_tender: tuple[Engine, Any, Any], signed_in: TestClient
) -> None:
    database, contract, _ = annexed_tender
    buyer_id = buyer_of(database, SOLE_TRADER)
    [(buyer_name, supplier_name)] = rows(
        database,
        "select b.name, s.name from contract c join buyer b on b.id = c.buyer_id"
        " join supplier s on s.id = c.supplier_id",
    )
    [(run_id,)] = rows(database, "select max(id) from pipeline_run")
    source = contract_source(database, SOLE_TRADER, contract)

    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    assert {item["level"] for item in tender["indicator_results"]} == {"lot", "contract"}
    [pair] = tender["pair_results"]
    assert pair == {
        "indicator_id": "repeated_single_bidder",
        "indicator_name": PAIR_NAME,
        "family": "connected_supplier",
        "catalogue_version": 1,
        "run_id": run_id,
        "level": "buyer_supplier_pair",
        "subject_key": f"{buyer_id}:7075839",
        "state": "no_data",
        "coverage": "no_data",
        "no_data_reason": "contracts_not_fetched",
        "value": 1.0,
        "is_absolute": True,
        "sentence": {
            "mk": "Индикатор за ризик „Ист единствен понудувач кај ист договорен орган“: Argos"
            " нема доволно податоци. Argos сѐ уште ги нема преземено сите договори објавени во"
            " овој период.",
            "en": "Risk Indicator “Repeated single Bidder at one Buyer”: Argos does not have"
            " enough data. Argos has not yet fetched every Contract published in the window.",
            "sq": None,
        },
        "source": source,
        "parameters": PAIR_PARAMETERS,
        "buyer_id": buyer_id,
        "buyer_name": buyer_name,
        "supplier_id": "7075839",
        "supplier_name": supplier_name,
        "is_sole_trader": True,
        "window_start": "2024-12-12",
        "window_end": "2026-12-11",
        "contracts_fetched_completely": False,
        "single_offer_tenders": 1,
        "unknown_tenders": 0,
        "competed_tenders": 0,
        "tenders": [
            {
                "notice_number": "21618/2026",
                "tender_id": COMPUTERS,
                "single_offer_lots": [1],
                "contracts": [{"contract_id": SOLE_TRADER, "day": "2026-12-03", "source": source}],
            }
        ],
        "unknown_notice_numbers": [],
    }


def triggered_pair_card(engine: Engine) -> dict[str, Any]:
    """The card of the triggered pair `repeated_pair` makes, as the written catalogue gives it."""
    [(buyer_id, buyer_name, supplier_name)] = rows(
        engine,
        "select distinct b.id, b.name, s.name from contract c join buyer b on b.id = c.buyer_id"
        " join supplier s on s.id = c.supplier_id",
    )
    [(run_id,)] = rows(engine, "select max(id) from pipeline_run")
    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    sources = {
        FIRST: contract_source(engine, FIRST, first),
        SECOND: contract_source(engine, SECOND, second),
        THIRD: contract_source(engine, THIRD, third),
    }
    return {
        "indicator_id": "repeated_single_bidder",
        "indicator_name": PAIR_NAME,
        "family": "connected_supplier",
        "catalogue_version": 1,
        "run_id": run_id,
        "level": "buyer_supplier_pair",
        "subject_key": f"{buyer_id}:{SUPPLIER}",
        "state": "triggered",
        "coverage": "data",
        "no_data_reason": None,
        "value": 3.0,
        "is_absolute": True,
        "sentence": {
            "mk": "Индикатор за ризик за преглед: од 12.12.2024 до 11.12.2026, добавувачот"
            f" {supplier_name} склучи договори со договорниот орган {buyer_name} во 3 различни"
            " тендери, во секој од нив како единствен понудувач за барем еден дел. Argos го"
            " означува ова од 3 тендери нагоре. Тоа е повод за преглед на овој пар договорен"
            " орган–добавувач, а не заклучок.",
            "en": "Risk Indicator for review: from 12 December 2024 to 11 December 2026,"
            f" Supplier {supplier_name} signed Contracts with Buyer {buyer_name} in 3 different"
            " Tenders, in each as the only Bidder for at least one Lot. Argos marks this from 3"
            " Tenders up. This is a prompt to review this Buyer–Supplier pair, not a"
            " conclusion.",
            "sq": None,
        },
        # All three were published at the same moment: the one with the smallest id.
        "source": sources[SECOND],
        "parameters": PAIR_PARAMETERS,
        "buyer_id": buyer_id,
        "buyer_name": buyer_name,
        "supplier_id": SUPPLIER,
        "supplier_name": supplier_name,
        "is_sole_trader": False,
        "window_start": "2024-12-12",
        "window_end": "2026-12-11",
        "contracts_fetched_completely": False,
        "single_offer_tenders": 3,
        "unknown_tenders": 0,
        "competed_tenders": 0,
        # Newest first; all three the same day, so by notice number, highest first.
        "tenders": [
            {
                "notice_number": notice_number,
                "tender_id": None,
                "single_offer_lots": [1],
                "contracts": [
                    {
                        "contract_id": contract_id,
                        "day": "2026-12-07",
                        "source": sources[contract_id],
                    }
                ],
            }
            for notice_number, contract_id in (
                ("90003/2026", THIRD),
                ("90002/2026", SECOND),
                ("18085/2026", FIRST),
            )
        ],
        "unknown_notice_numbers": [],
    }


def test_a_supplier_has_its_risk_scores_and_its_pairs_results_with_complete_evidence_cards(
    repeated_pair: Engine, signed_in: TestClient
) -> None:
    supplier = signed_in.get(f"/api/suppliers/{SUPPLIER}").json()

    scores = supplier["risk_scores"]
    assert by_family(scores) == {
        **dict.fromkeys(FAMILIES, NO_FAMILY_DATA),
        "connected_supplier": {"score": 100.0, "coverage": 1.0},
    }
    assert scores["composite"] == {"score": 100.0, "coverage": pytest.approx(0.2)}
    assert supplier["indicator_results"] == [triggered_pair_card(repeated_pair)]


def test_a_buyer_has_its_risk_scores_and_its_pairs_results_with_complete_evidence_cards(
    repeated_pair: Engine, signed_in: TestClient
) -> None:
    buyer = signed_in.get(f"/api/buyers/{buyer_of(repeated_pair, FIRST)}").json()

    scores = buyer["risk_scores"]
    assert by_family(scores) == {
        **dict.fromkeys(FAMILIES, NO_FAMILY_DATA),
        "connected_supplier": {"score": 100.0, "coverage": 1.0},
    }
    assert scores["composite"] == {"score": 100.0, "coverage": pytest.approx(0.2)}
    assert buyer["indicator_results"] == [triggered_pair_card(repeated_pair)]


def test_a_buyer_without_pair_results_shows_every_family_as_no_data(
    database: Engine, signed_in: TestClient
) -> None:
    load(database, contracts.case("several-lots"))  # No window: no pair result
    [(buyer_id,)] = rows(database, "select buyer_id from contract")

    buyer = signed_in.get(f"/api/buyers/{buyer_id}").json()

    assert buyer["indicator_results"] == []
    assert by_family(buyer["risk_scores"]) == dict.fromkeys(FAMILIES, NO_FAMILY_DATA)
    assert buyer["risk_scores"]["composite"] == NO_FAMILY_DATA


def test_a_supplier_that_could_be_a_natural_person_has_no_risk_score(
    database: Engine, signed_in: TestClient
) -> None:
    fetched_completely(database, "contracts", *SIX_WEEKS)
    load(database, changed(undivided_with_one_offer(), without_a_number))
    [(supplier_id,)] = rows(database, "select supplier_id from contract")

    supplier = signed_in.get(f"/api/suppliers/{supplier_id}").json()

    assert supplier_id.startswith("n-")
    assert (supplier["risk_scores"], supplier["indicator_results"]) == (None, [])


def test_responses_with_the_new_results_use_no_verdict_word(
    annexed_tender: tuple[Engine, Any, Any], signed_in: TestClient
) -> None:
    database, _, _ = annexed_tender
    load(database, *in_tenders(undivided_with_one_offer(), 3))
    buyers = [buyer_id for (buyer_id,) in rows(database, "select distinct buyer_id from contract")]

    responses = [
        signed_in.get(f"/api/tenders/{COMPUTERS}"),
        signed_in.get(f"/api/suppliers/{SUPPLIER}"),
        signed_in.get("/api/suppliers/7075839"),
        *(signed_in.get(f"/api/buyers/{buyer_id}") for buyer_id in buyers),
    ]

    states = {
        item["indicator_id"]: item["state"]
        for response in responses
        for key in ("indicator_results", "pair_results")
        for item in response.json().get(key, [])
    }
    assert states["large_annex_increase"] == "triggered"
    assert "repeated_single_bidder" in states
    for response in responses:
        assert verdict_words(response.text) == []
