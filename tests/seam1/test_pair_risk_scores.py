"""Seam 1, the Risk Scores of Buyers and Suppliers, from repeated_single_bidder.

The written catalogue's Scoring section (docs/indicator-catalogue.md): a pair result counts
for its Buyer, always, and for its Supplier, when it may receive a Risk Score. Its strength
there is 1 if any of their pairs with data is triggered, else 0; its coverage the share of
their pairs with data. A Buyer or Supplier can only have a Connected Supplier score, so its
composite equals that score, with a coverage of at most 0.2 (one family of five). A family
without data is "no data", never 0.

The pairs are made as in test_repeated_single_bidder.py: the another-spelling Contract record
(notice 18085/2026, one offer, Supplier ЕМБС 5774969) copied into further Tenders.
"""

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
    without_a_number,
)
from tests.support.databases import rows
from tests.support.records import changed

SUPPLIER = "5774969"
FIRST = "5e26ca48-e2cc-423e-bc43-3d46a6f46e87"
NO_DATA = [("composite", None, 0.0), ("connected_supplier", None, 0.0)]


def load(engine: Engine, exchanges: list[Any], window: Window) -> None:
    fetched_completely(engine, "contracts", *window)
    records.load(engine, exchanges)


def scores(engine: Engine, subject_type: str, subject_id: str) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select family, score, coverage from risk_score where subject_type = :type"
        ' and subject_id = :id order by family collate "C"',
        type=subject_type,
        id=subject_id,
    )


def test_a_triggered_pair_gives_its_buyer_and_supplier_a_connected_supplier_score_of_100(
    database: Engine,
) -> None:
    load(database, in_tenders(undivided_with_one_offer(), 3), SIX_WEEKS)

    scored = [("composite", 100.0, pytest.approx(0.2)), ("connected_supplier", 100.0, 1.0)]
    assert scores(database, "buyer", buyer_of(database, FIRST)) == scored
    assert scores(database, "supplier", SUPPLIER) == scored


def test_a_pair_not_triggered_scores_0_with_full_coverage(database: Engine) -> None:
    load(database, in_tenders(undivided_with_one_offer(), 2), TWO_YEARS)

    scored = [("composite", 0.0, pytest.approx(0.2)), ("connected_supplier", 0.0, 1.0)]
    assert scores(database, "buyer", buyer_of(database, FIRST)) == scored
    assert scores(database, "supplier", SUPPLIER) == scored


def test_a_pair_without_data_gives_no_score_rather_than_0(database: Engine) -> None:
    load(database, in_tenders(undivided_with_one_offer(), 2), SIX_WEEKS)

    assert scores(database, "buyer", buyer_of(database, FIRST)) == NO_DATA
    assert scores(database, "supplier", SUPPLIER) == NO_DATA


def test_every_buyer_and_every_supplier_that_may_receive_a_risk_score_is_scored(
    database: Engine,
) -> None:
    # Two pairs, one Tender each, in a window not fetched completely: both without data.
    # The Bidders of several-lots (18807/2026) that signed nothing have no pair at all.
    load(database, [contracts.case("several-lots"), contracts.case("sole-trader")], SIX_WEEKS)

    assert rows(
        database,
        "select state, count(*) from indicator_result where level = 'buyer_supplier_pair'"
        " group by state",
    ) == [("no_data", 2)]
    for subject_type in ("buyer", "supplier"):
        assert rows(
            database,
            "select family, count(score), max(coverage) from risk_score where subject_type = :type"
            ' group by family order by family collate "C"',
            type=subject_type,
        ) == [("composite", 0, 0.0), ("connected_supplier", 0, 0.0)]
    assert rows(
        database,
        "select count(distinct subject_id) from risk_score where subject_type = 'buyer'",
    ) == rows(database, "select count(*) from buyer")
    assert rows(
        database,
        "select count(distinct subject_id) from risk_score where subject_type = 'supplier'",
    ) == rows(database, "select count(*) from supplier where id ~ '^[0-9]{7}$' or is_sole_trader")


def test_a_buyer_with_a_triggered_pair_and_a_pair_without_data_scores_100_with_half_coverage(
    database: Engine,
) -> None:
    def another_supplier(record: dict[str, Any]) -> None:
        record["Information"]["VendorEmb"] = "1234567"

    second_supplier = changed(
        in_another_tender(undivided_with_one_offer(), made_up_id(9), "90009/2026"),
        another_supplier,
    )
    load(database, [*in_tenders(undivided_with_one_offer(), 3), second_supplier], SIX_WEEKS)

    assert scores(database, "buyer", buyer_of(database, FIRST)) == [
        ("composite", 100.0, pytest.approx(0.5 / 5)),
        ("connected_supplier", 100.0, 0.5),
    ]
    assert scores(database, "supplier", "1234567") == NO_DATA


def test_a_party_that_could_be_a_natural_person_gets_no_risk_score_and_its_buyer_no_signal(
    database: Engine,
) -> None:

    load(database, in_tenders(changed(undivided_with_one_offer(), without_a_number), 3), SIX_WEEKS)

    [(supplier_id, is_sole_trader)] = rows(
        database,
        "select id, is_sole_trader from supplier where id in (select supplier_id from contract)",
    )
    assert supplier_id.startswith("n-")
    assert not is_sole_trader
    assert scores(database, "supplier", supplier_id) == []
    assert rows(
        database, "select count(*) from indicator_result where supplier_id is not null"
    ) == [(0,)]
    assert scores(database, "buyer", buyer_of(database, FIRST)) == NO_DATA


def test_a_sole_trader_keyed_by_its_name_gets_a_risk_score(database: Engine) -> None:

    load(
        database, in_tenders(changed(contracts.case("sole-trader"), without_a_number), 3), SIX_WEEKS
    )

    [(supplier_id, is_sole_trader)] = rows(
        database,
        "select id, is_sole_trader from supplier where id in (select supplier_id from contract)",
    )
    assert supplier_id.startswith("n-")
    assert is_sole_trader
    assert scores(database, "supplier", supplier_id) == [
        ("composite", 100.0, pytest.approx(0.2)),
        ("connected_supplier", 100.0, 1.0),
    ]
