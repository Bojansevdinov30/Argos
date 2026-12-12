"""Seam 1, the Risk Indicator repeated_single_bidder: what a pipeline run leaves in
indicator_result.

Run the pipeline on recorded Contract records, then check the results it stored. The
formula is the written catalogue's (docs/indicator-catalogue.md, `repeated_single_bidder`).
The recordings hold no Buyer–Supplier pair with Contracts in several Tenders, so the tests
copy one Contract record into further Tenders of the same pair
(tests/support/contracts.py: `in_another_tender`, `in_tenders`). The record copied most,
another-spelling (`undivided_with_one_offer`: notice 18085/2026), is an undivided Tender
with one offer, published on 07.12.2026 and signed on 24.11.2026; its Supplier has the
ЕМБС 5774969.

The window ends on the day the `contracts` kind is fetched through. Every test records a
window the way the backfill does (tests/support/backfill_windows.py).
"""

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine

from tests.support import contracts, records
from tests.support.backfill_windows import SIX_WEEKS, TWO_YEARS, Window, fetched_completely
from tests.support.contracts import (
    buyer_of,
    in_another_tender,
    in_tenders,
    made_up_id,
    undivided_with_one_offer,
    with_lots,
    without_a_number,
)
from tests.support.databases import rows
from tests.support.records import changed

SUPPLIER = "5774969"
FIRST = "5e26ca48-e2cc-423e-bc43-3d46a6f46e87"  # The recorded Contract, notice 18085/2026
SECOND, THIRD = made_up_id(2), made_up_id(3)
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"


def without_offer_counts(record: dict[str, Any]) -> None:
    record["Information"]["NumberOfOffers"] = None


def with_two_offers(record: dict[str, Any]) -> None:
    record["Information"]["NumberOfOffers"] = 2


def load(engine: Engine, *exchanges: Any, window: Window) -> None:
    fetched_completely(engine, "contracts", *window)
    records.load(engine, exchanges)


def results(engine: Engine) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select subject_key, state, value, no_data_reason, buyer_id, supplier_id"
        " from indicator_result where indicator_id = 'repeated_single_bidder'"
        ' order by subject_key collate "C"',
    )


def evidence(engine: Engine) -> dict[str, Any]:
    [(found,)] = rows(
        engine,
        "select evidence from indicator_result where indicator_id = 'repeated_single_bidder'",
    )
    assert isinstance(found, dict)
    return found


def test_a_pair_with_single_offer_contracts_in_3_different_tenders_is_triggered(
    database: Engine,
) -> None:
    load(database, *in_tenders(undivided_with_one_offer(), 3), window=SIX_WEEKS)

    buyer_id = buyer_of(database, FIRST)
    assert results(database) == [
        (f"{buyer_id}:{SUPPLIER}", "triggered", Decimal(3), None, buyer_id, SUPPLIER)
    ]
    found = evidence(database)
    assert (
        found["single_offer_tenders"],
        found["unknown_tenders"],
        found["competed_tenders"],
        found["contracts_fetched_completely"],
        found["window_start"],
        found["window_end"],
    ) == (3, 0, 0, False, "2024-12-12", "2026-12-11")  # Triggered whatever the coverage
    # All three published the same day: newest first, then by notice number, highest first.
    assert [tender["notice_number"] for tender in found["tenders"]] == [
        "90003/2026",
        "90002/2026",
        "18085/2026",
    ]
    assert [tender["single_offer_lots"] for tender in found["tenders"]] == [[1], [1], [1]]
    assert [(item["contract_id"], item["day"]) for item in found["tenders"][2]["contracts"]] == [
        (FIRST, "2026-12-07")
    ]


def test_several_contracts_of_one_tender_count_as_one_tender(database: Engine) -> None:
    # Three Contract records of notice 18487/2026 between the same Buyer and Supplier, for
    # its Lots 14, 22 and 23, each with one offer: three single-offer Lots, one Tender.
    # Counted by Lot, the pair would reach the threshold of 3.
    divided = contracts.case("realized-in-part")
    load(
        database,
        with_lots(divided, [14]),
        with_lots(in_another_tender(divided, SECOND, "18487/2026"), [22]),
        with_lots(in_another_tender(divided, THIRD, "18487/2026"), [23]),
        window=TWO_YEARS,
    )

    [(_, state, value, reason, _, supplier_id)] = results(database)
    assert (state, value, reason, supplier_id) == ("not_triggered", Decimal(1), None, "4126246")
    [tender] = evidence(database)["tenders"]
    assert tender["notice_number"] == "18487/2026"
    assert tender["single_offer_lots"] == [14, 22, 23]
    assert len(tender["contracts"]) == 3


def test_a_pair_below_the_threshold_is_not_triggered_over_a_window_fetched_completely(
    database: Engine,
) -> None:
    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(database, first, second, changed(third, with_two_offers), window=TWO_YEARS)

    [(_, state, value, reason, _, _)] = results(database)
    assert (state, value, reason) == ("not_triggered", Decimal(2), None)
    found = evidence(database)
    assert (
        found["single_offer_tenders"],
        found["competed_tenders"],
        found["contracts_fetched_completely"],
    ) == (2, 1, True)


@pytest.mark.parametrize("window", [TWO_YEARS, SIX_WEEKS], ids=["complete", "not-complete"])
def test_tenders_without_a_usable_number_of_offers_that_could_reach_the_threshold_give_no_data(
    database: Engine, window: Window
) -> None:
    # Checked before whether the window is fetched completely (the No data table's order).
    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(database, first, second, changed(third, without_offer_counts), window=window)

    [(_, state, value, reason, _, _)] = results(database)
    assert (state, value, reason) == ("no_data", Decimal(2), "offer_counts_unknown")
    assert evidence(database)["unknown_notice_numbers"] == ["90003/2026"]


def test_a_pair_below_the_threshold_has_no_data_while_the_window_is_not_fetched_completely(
    database: Engine,
) -> None:
    load(database, *in_tenders(undivided_with_one_offer(), 2), window=SIX_WEEKS)

    [(_, state, value, reason, _, _)] = results(database)
    assert (state, value, reason) == ("no_data", Decimal(2), "contracts_not_fetched")


def test_contracts_outside_the_window_are_not_counted(database: Engine) -> None:
    def published_in_2024(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = "/Date(1733900400000)/"  # 11.12.2024, in Skopje

    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(database, first, second, changed(third, published_in_2024), window=TWO_YEARS)

    [(_, state, value, _, _, _)] = results(database)
    assert (state, value) == ("not_triggered", Decimal(2))


def test_a_contract_without_a_publication_date_falls_in_the_window_by_its_signing_day(
    database: Engine,
) -> None:
    def unpublished(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = None

    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(database, first, second, changed(third, unpublished), window=SIX_WEEKS)

    [(_, state, value, _, _, _)] = results(database)
    assert (state, value) == ("triggered", Decimal(3))
    tenders = evidence(database)["tenders"]
    assert [tender["notice_number"] for tender in tenders][-1] == "90003/2026"  # The oldest
    [contract] = tenders[-1]["contracts"]
    assert (contract["contract_id"], contract["day"]) == (THIRD, "2026-11-24")


def test_a_contract_with_neither_date_is_left_out(database: Engine) -> None:
    def undated(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = None
        record["Information"]["AssignementDate"] = None

    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(database, first, second, changed(third, undated), window=TWO_YEARS)

    [(_, state, value, _, _, _)] = results(database)
    assert (state, value) == ("not_triggered", Decimal(2))


def test_no_pair_has_a_result_while_contracts_have_no_final_day(database: Engine) -> None:
    records.load(database, in_tenders(undivided_with_one_offer(), 3))

    assert results(database) == []


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        pytest.param("another-spelling", [], id="a-party-keyed-by-its-name"),
        pytest.param("sole-trader", ["triggered"], id="a-sole-trader-keyed-by-its-name"),
    ],
)
def test_no_pair_result_is_written_for_a_supplier_that_may_not_receive_a_risk_score(
    database: Engine, record: str, expected: list[str]
) -> None:
    unnumbered = changed(contracts.case(record), without_a_number)
    load(database, *in_tenders(unnumbered, 3), window=SIX_WEEKS)

    [(supplier_id,)] = rows(database, "select distinct supplier_id from contract")
    assert supplier_id.startswith("n-")
    assert [state for _, state, *_ in results(database)] == expected


def test_the_source_is_the_latest_published_contract_of_the_single_offer_tenders(
    database: Engine,
) -> None:
    def published_later(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = "/Date(1796900000000)/"  # 10.12.2026

    first, second, third = in_tenders(undivided_with_one_offer(), 3)
    load(
        database,
        first,
        changed(second, published_later),
        changed(changed(third, published_later), with_two_offers),
        window=TWO_YEARS,
    )

    # The competed Tender's Contract has the same day; the single-offer one is the source.
    found = evidence(database)
    assert found["source"]["portal_url"] == f"{CONTRACT_PAGE}{SECOND}"
    assert [tender["notice_number"] for tender in found["tenders"]] == [
        "90002/2026",
        "18085/2026",
    ]
