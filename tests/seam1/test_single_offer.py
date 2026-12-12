"""Seam 1, the Risk Indicator single_offer: what a pipeline run leaves in indicator_result.

Run the pipeline on recorded Contract records and notices, then check the results it
stored. The formula is the written catalogue's (docs/indicator-catalogue.md,
`single_offer`); the expected figures are read off the recorded records by hand:
- sole-trader (13662/2026), another-spelling (18085/2026), framework-agreement
  (19010/2026): undivided, one offer;
- awarded-the-higher-of-two-offers (16612/2026): undivided, two offers;
- several-lots (18807/2026): Lots 1, 2 and 3 with 7, 5 and 3 offers;
- the contracts recording (16185/2026): Lots 1 and 2 in one record, Lot 3 in another, one
  offer each.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine

import pipeline
from pipeline.catalogue import CATALOGUE_VERSION
from tests.support import contracts, records
from tests.support.contracts import case, relabelled
from tests.support.databases import core_rows_as_json, rows
from tests.support.portal import RECORDING, load_recorded_notices
from tests.support.records import changed

CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
NOTICE_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/"
SOLE_TRADER = "9094d5a5-ff79-440b-b9d4-42d8bf25f6b3"  # 13662/2026
ANOTHER_SPELLING = "5e26ca48-e2cc-423e-bc43-3d46a6f46e87"  # 18085/2026
HYGIENE_LOT_3 = "5c20d2fb-504c-4b87-9ad0-114f82193336"  # 16185/2026, Lot 3, one offer
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026, undivided
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # Notice 21617/2026, Lots 1 to 5
EXCLUDED = "ProcedureForTalkingWithoutPreviousAnnouncement"


def results(engine: Engine) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select subject_key, state, value, no_data_reason from indicator_result"
        " where indicator_id = 'single_offer' order by subject_key collate \"C\"",
    )


def evidence(engine: Engine, subject_key: str) -> dict[str, Any]:
    [(found,)] = rows(
        engine,
        "select evidence from indicator_result where subject_key = :key",
        key=subject_key,
    )
    assert isinstance(found, dict)
    return found


def snapshot_of(engine: Engine, table: str, row_id: str) -> int:
    [(snapshot_id,)] = rows(engine, f"select snapshot_id from {table} where id = :id", id=row_id)
    assert isinstance(snapshot_id, int)
    return snapshot_id


def test_a_lot_with_one_offer_is_triggered_and_a_lot_with_two_is_not(database: Engine) -> None:
    contracts.load(database, case("sole-trader"), case("awarded-the-higher-of-two-offers"))

    assert results(database) == [
        ("13662/2026:1", "triggered", Decimal(1), None),
        ("16612/2026:1", "not_triggered", Decimal(2), None),
    ]


def test_a_result_is_stored_with_its_indicator_family_level_coverage_and_run(
    database: Engine,
) -> None:
    records.record(database, [case("sole-trader")])
    run_id = pipeline.run(database)

    assert rows(
        database,
        "select indicator_id, family, level, is_absolute, has_data, run_id, catalogue_version,"
        " tender_id, buyer_id, supplier_id from indicator_result"
        " where indicator_id = 'single_offer'",
    ) == [
        (
            "single_offer",
            "procedural_abuse",
            "lot",
            True,
            True,
            run_id,
            CATALOGUE_VERSION,
            None,
            None,
            None,
        )
    ]


def test_each_lot_of_a_divided_tender_has_its_own_result(database: Engine) -> None:
    contracts.load(database, case("several-lots"), *contracts.recorded_contracts())

    assert results(database) == [
        ("16185/2026:1", "triggered", Decimal(1), None),
        ("16185/2026:2", "triggered", Decimal(1), None),
        ("16185/2026:3", "triggered", Decimal(1), None),
        ("18807/2026:1", "not_triggered", Decimal(7), None),
        ("18807/2026:2", "not_triggered", Decimal(5), None),
        ("18807/2026:3", "not_triggered", Decimal(3), None),
    ]


def test_a_framework_agreement_with_one_offer_is_triggered(database: Engine) -> None:
    contracts.load(database, case("framework-agreement"))

    assert results(database) == [("19010/2026:1", "triggered", Decimal(1), None)]


def test_a_lot_of_a_tender_without_a_contract_record_has_no_data(database: Engine) -> None:
    load_recorded_notices(database)

    assert results(database) == [
        ("21300/2026:1", "no_data", None, "no_contract_record"),
        ("21617/2026:1", "no_data", None, "no_contract_record"),
        ("21617/2026:2", "no_data", None, "no_contract_record"),
        ("21617/2026:3", "no_data", None, "no_contract_record"),
        ("21617/2026:4", "no_data", None, "no_contract_record"),
        ("21617/2026:5", "no_data", None, "no_contract_record"),
        ("21618/2026:1", "no_data", None, "no_contract_record"),
        ("21619/2026:1", "no_data", None, "no_contract_record"),
    ]
    assert rows(
        database,
        "select distinct has_data, tender_id::text from indicator_result"
        " where subject_key like '21617/2026:%'",
    ) == [(False, X_RAY_SUPPLIES)]


@pytest.mark.parametrize("unknown", [0, None])
def test_a_lot_whose_records_give_no_number_of_offers_has_no_data(
    database: Engine, unknown: int | None
) -> None:
    def forget_the_offers(record: dict[str, Any]) -> None:
        record["Information"]["NumberOfOffers"] = unknown

    contracts.load(database, changed(case("sole-trader"), forget_the_offers))

    assert results(database) == [("13662/2026:1", "no_data", None, "offer_count_missing")]


def test_a_lot_with_one_offer_and_two_suppliers_has_no_data(database: Engine) -> None:
    # Both records are undivided Tenders with one offer, by different Suppliers.
    contracts.load(
        database, case("sole-trader"), relabelled(case("another-spelling"), "13662/2026")
    )

    assert results(database) == [
        ("13662/2026:1", "no_data", Decimal(1), "offer_count_contradicts_suppliers")
    ]


def test_a_lot_in_two_records_takes_the_largest_number_of_offers(database: Engine) -> None:
    # several-lots' Lot 3 had 3 offers. The relabelled record's Lot 3 had 1 offer, and it is
    # made the Lot's main record by its earlier publication, so the larger count is not the
    # main record's.
    def published_in_november(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = "/Date(1795000000000)/"  # 18 November 2026

    one_offer = relabelled(contracts.recorded_contracts()[1], "18807/2026")
    contracts.load(database, case("several-lots"), changed(one_offer, published_in_november))

    assert results(database)[2] == ("18807/2026:3", "not_triggered", Decimal(3), None)
    assert evidence(database, "18807/2026:3")["source"]["portal_url"] == (
        f"{CONTRACT_PAGE}{HYGIENE_LOT_3}"
    )


def test_a_lot_with_one_excluded_record_among_others_gets_no_result(database: Engine) -> None:
    def negotiated(record: dict[str, Any]) -> None:
        record.update(TypeOfProcedureId=7, TypeOfProcedure="Постапка со преговарање")

    contracts.load(
        database,
        case("sole-trader"),
        changed(relabelled(case("another-spelling"), "13662/2026"), negotiated),
        case("awarded-the-higher-of-two-offers"),
    )

    assert results(database) == [("16612/2026:1", "not_triggered", Decimal(2), None)]


def test_a_lot_whose_procedure_type_is_not_known_is_not_excluded(database: Engine) -> None:
    def unknown_procedure(record: dict[str, Any]) -> None:
        record.update(TypeOfProcedureId=None, TypeOfProcedure=None)

    contracts.load(database, changed(case("sole-trader"), unknown_procedure))

    assert rows(database, "select procedure_type from contract") == [(None,)]
    assert results(database) == [("13662/2026:1", "triggered", Decimal(1), None)]


def test_the_lots_of_tenders_that_share_a_notice_number_are_left_out(database: Engine) -> None:
    # Relabelled, the notice 21619/2026 shares its number with the Tender of 21618/2026.
    def numbered_21618(record: dict[str, Any]) -> None:
        record["DecisionNumber"] = "21618/2026"

    load_recorded_notices(database)
    records.load(database, [changed(RECORDING.notice("21619/2026"), numbered_21618)])

    assert rows(database, "select count(*) from tender where notice_number = '21618/2026'") == [
        (2,)
    ]
    assert [key for key, *_ in results(database)] == [
        "21300/2026:1",
        "21617/2026:1",
        "21617/2026:2",
        "21617/2026:3",
        "21617/2026:4",
        "21617/2026:5",
    ]


def test_a_lot_of_a_tender_negotiated_without_a_notice_gets_no_result(database: Engine) -> None:
    def negotiated(record: dict[str, Any]) -> None:
        record.update(TypeOfProcedureId=7, TypeOfProcedure="Постапка со преговарање")

    contracts.load(database, changed(case("sole-trader"), negotiated), case("another-spelling"))

    assert results(database) == [("18085/2026:1", "triggered", Decimal(1), None)]


def test_a_lot_without_records_of_a_tender_negotiated_without_a_notice_gets_no_result(
    database: Engine,
) -> None:
    def negotiated(record: dict[str, Any]) -> None:
        record["ProcedureType"] = EXCLUDED

    records.load(database, [changed(RECORDING.notice("21618/2026"), negotiated)])

    assert results(database) == []


def test_the_evidence_of_a_triggered_lot_names_its_tender_figures_and_sources(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("sole-trader"), "21618/2026"))

    found = evidence(database, "21618/2026:1")
    published_at = found["contracts"][0].pop("published_at")
    assert found == {
        "notice_number": "21618/2026",
        "lot_number": 1,
        "lot_subject": rows(database, "select subject from award")[0][0],
        "offer_count": 1,
        "tender_id": COMPUTERS,
        "procedure_type": "LowEstimatedValueProcedure",  # The Contract record's
        "offers_are_unit_prices": False,
        "contracts": [
            {
                "contract_id": SOLE_TRADER,
                "supplier_id": "7075839",
                "is_framework_agreement": False,
                "number_of_offers": 1,
                "source": {
                    "portal_url": f"{CONTRACT_PAGE}{SOLE_TRADER}",
                    "snapshot_id": snapshot_of(database, "contract", SOLE_TRADER),
                },
            }
        ],
        "source": {
            "portal_url": f"{CONTRACT_PAGE}{SOLE_TRADER}",
            "snapshot_id": snapshot_of(database, "contract", SOLE_TRADER),
        },
    }
    assert datetime.fromisoformat(published_at) == rows(
        database, "select published_at from contract"
    )[0][0].astimezone(UTC)
    assert rows(
        database, "select tender_id::text from indicator_result where subject_key = '21618/2026:1'"
    ) == [(COMPUTERS,)]


def test_the_evidence_of_a_lot_without_records_points_at_its_tenders_page(
    database: Engine,
) -> None:
    load_recorded_notices(database)

    assert evidence(database, "21618/2026:1") == {
        "notice_number": "21618/2026",
        "lot_number": 1,
        "lot_subject": rows(database, "select subject from tender where id = :id", id=COMPUTERS)[0][
            0
        ],
        "offer_count": None,
        "tender_id": COMPUTERS,
        "procedure_type": "SimplifiedOpenProcedure",
        "offers_are_unit_prices": False,
        "contracts": [],
        "source": {
            "portal_url": f"{NOTICE_PAGE}{COMPUTERS}/14",
            "snapshot_id": snapshot_of(database, "tender", COMPUTERS),
        },
    }


def test_the_main_record_of_a_lot_is_the_one_published_first(database: Engine) -> None:
    # The relabelled sole-trader record was published on 3 December, the another-spelling
    # record of notice 18085/2026 on 7 December.
    contracts.load(
        database, case("another-spelling"), relabelled(case("sole-trader"), "18085/2026")
    )

    found = evidence(database, "18085/2026:1")
    assert [item["contract_id"] for item in found["contracts"]] == [SOLE_TRADER, ANOTHER_SPELLING]
    assert found["source"]["portal_url"] == f"{CONTRACT_PAGE}{SOLE_TRADER}"
    assert (
        found["lot_subject"]
        == rows(database, "select subject from award where contract_id = :id", id=SOLE_TRADER)[0][0]
    )


def test_a_second_run_replaces_the_first_runs_results_and_changes_nothing_else(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    records.record(
        database,
        [relabelled(case("sole-trader"), "21618/2026"), *contracts.recorded_contracts()],
    )
    first_run = pipeline.run(database)
    first = _without_runs(database)

    second_run = pipeline.run(database)

    assert second_run != first_run
    assert _without_runs(database) == first
    assert rows(database, "select distinct run_id from indicator_result") == [(second_run,)]
    assert rows(database, "select distinct run_id from risk_score") == [(second_run,)]


def _without_runs(engine: Engine) -> dict[str, list[dict[str, Any]]]:
    """Every core, result and score row, with the run ids left out."""
    tables: dict[str, list[dict[str, Any]]] = json.loads(core_rows_as_json(engine))
    for table in ("indicator_result", "risk_score"):
        assert tables[table]
        for row in tables[table]:
            row.pop("run_id")
    return tables
