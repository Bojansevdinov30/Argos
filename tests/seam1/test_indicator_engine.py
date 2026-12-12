"""Seam 1, the indicator engine and the scorer, with a stand-in indicator.

These are tests of the engine (`pipeline.indicators`) and the scorer (`pipeline.scorer`),
not of a Risk Indicator: the code catalogue has no Buyer–Supplier pair indicator yet, so a
stand-in shaped like repeated_single_bidder gives one triggered result for every Buyer and
Supplier with a Contract between them, counting for both. Contract records go through the
pipeline as usual; then the engine and the scorer run on the stand-in alone.

The rules they keep come from the written catalogue (docs/indicator-catalogue.md):
- no Buyer–Supplier pair result is written for a Supplier that may not receive a Risk
  Score (one keyed `x-` or `n-` that is not a Sole Trader), so it counts for neither the
  Buyer nor the Supplier;
- an indicator that applies "always" at a kind of subject gives every subject of that kind
  a score, "no data" where it has no result.
"""

from typing import Any

import pytest
from sqlalchemy import Engine

from pipeline.catalogue import CountsFor, Indicator, Wording
from pipeline.indicators import compute_indicators
from pipeline.scorer import score
from tests.support import contracts
from tests.support.contracts import case
from tests.support.databases import rows
from tests.support.records import changed

EVERY_PAIR_TRIGGERED = Indicator(
    id="every_pair_triggered",
    name=Wording(mk="Секој пар", en="Every pair"),
    family="connected_supplier",
    level="buyer_supplier_pair",
    is_absolute=True,
    weight=1,
    parameters={},
    no_data_reasons=(),
    evidence_fields=(),
    template=Wording(mk="Индикатор за ризик за преглед.", en="Risk Indicator for review."),
    counts_for=(CountsFor("buyer", "any"), CountsFor("supplier", "any")),
    results_query="select distinct c.buyer_id || ':' || c.supplier_id as subject_key,"
    " :triggered as state, 1 as value, null as no_data_reason, null::uuid as tender_id,"
    " c.buyer_id, c.supplier_id, '{}'::jsonb as evidence from contract c",
    order_by=(),
)


def without_a_number(record: dict[str, Any]) -> None:
    record["Information"]["VendorEmb"] = None


def run_engine_and_scorer(engine: Engine, indicator: Indicator) -> None:
    [(run_id,)] = rows(engine, "select max(id) from pipeline_run")
    with engine.begin() as connection:
        compute_indicators(connection, run_id, (indicator,))
        score(connection, run_id, (indicator,))


def scores(engine: Engine, subject_type: str, subject_id: str) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select family, score, coverage from risk_score where subject_type = :type"
        ' and subject_id = :id order by family collate "C"',
        type=subject_type,
        id=subject_id,
    )


def supplier_of(engine: Engine, notice_number: str) -> tuple[str, str]:
    """The Buyer and the Supplier of the Contract of this notice."""
    [(buyer_id, supplier_id)] = rows(
        engine,
        "select buyer_id, supplier_id from contract where notice_number = :number",
        number=notice_number,
    )
    return buyer_id, supplier_id


def test_no_pair_result_is_written_or_scored_for_a_supplier_that_may_not_receive_a_risk_score(
    database: Engine,
) -> None:
    contracts.load(
        database,
        case("several-lots"),  # 18807/2026: a Supplier with a 7-digit ЕМБС
        changed(case("sole-trader"), without_a_number),  # 13662/2026: a Sole Trader, keyed n-
        case("group-bid-with-a-foreign-bidder"),  # 23424/2025: a foreign Supplier, keyed x-
        changed(case("awarded-the-higher-of-two-offers"), without_a_number),  # 16612/2026: n-
    )
    run_engine_and_scorer(database, EVERY_PAIR_TRIGGERED)

    may = [supplier_of(database, number) for number in ("18807/2026", "13662/2026")]
    may_not = [supplier_of(database, number) for number in ("23424/2025", "16612/2026")]
    assert may[0][1] == "6115144"
    assert may[1][1].startswith("n-")
    assert [supplier_id[:2] for _, supplier_id in may_not] == ["x-", "n-"]
    assert sorted(rows(database, "select subject_key from indicator_result")) == sorted(
        (f"{buyer_id}:{supplier_id}",) for buyer_id, supplier_id in may
    )
    scored = [("composite", 100.0, pytest.approx(0.2)), ("connected_supplier", 100.0, 1.0)]
    for buyer_id, supplier_id in may:
        assert scores(database, "buyer", buyer_id) == scored
        assert scores(database, "supplier", supplier_id) == scored
    for buyer_id, supplier_id in may_not:
        assert scores(database, "buyer", buyer_id) == []  # Its Buyer loses the pair's signal
        assert scores(database, "supplier", supplier_id) == []


def test_an_indicator_that_applies_always_gives_every_subject_a_score_no_data_without_results(
    database: Engine,
) -> None:
    # Like repeated_single_bidder at a Buyer ("always") and at a Supplier that may receive a
    # Risk Score: here only the pair of the Contract of notice 18807/2026 has a result.
    applies_always = Indicator(
        **{
            **vars(EVERY_PAIR_TRIGGERED),
            "counts_for": (
                CountsFor("buyer", "any", applies="always"),
                CountsFor("supplier", "any", applies="always"),
            ),
            "results_query": EVERY_PAIR_TRIGGERED.results_query
            + " where c.notice_number = '18807/2026'",
        }
    )
    contracts.load(database, case("several-lots"), case("sole-trader"))
    run_engine_and_scorer(database, applies_always)

    buyer_with_a_result, _ = supplier_of(database, "18807/2026")
    buyer_without, sole_trader = supplier_of(database, "13662/2026")
    assert scores(database, "buyer", buyer_with_a_result) == [
        ("composite", 100.0, pytest.approx(0.2)),
        ("connected_supplier", 100.0, 1.0),
    ]
    no_data = [("composite", None, 0.0), ("connected_supplier", None, 0.0)]
    assert scores(database, "buyer", buyer_without) == no_data
    assert scores(database, "supplier", sole_trader) == no_data
    # Every Supplier that may receive a Risk Score is scored, every other one is not.
    assert rows(
        database,
        "select count(distinct subject_id) from risk_score where subject_type = 'supplier'",
    ) == rows(database, "select count(*) from supplier where id ~ '^[0-9]{7}$' or is_sole_trader")
