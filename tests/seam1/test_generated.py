"""Seam 1, the generated signals (pipeline/generated.py, docs/indicator-catalogue.md
"Generated signals"): stand-ins for the data Argos lacks, stored apart and labelled.

The recorded notices (Tenders and their Lots) and Contract records go through the
pipeline; then the generator runs and the pipeline recomputes every result and score.
"""

from typing import Any

import pytest
from sqlalchemy import Engine

import pipeline
from pipeline import generated
from pipeline.catalogue import GENERATED, may_receive_a_risk_score
from tests.support import contracts
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices

LOT_SIGNALS = {
    generated.RESTRICTIVE_REQUIREMENTS,
    generated.TIGHT_OFFER_SPREAD,
    generated.BIDDERS_STAYED_AWAY,
    generated.PRICE_DEVIATION,
}


@pytest.fixture
def loaded(database: Engine) -> Engine:
    load_recorded_notices(database)
    contracts.load(database)
    return database


def generate(engine: Engine, seed: int = generated.DEFAULT_SEED) -> list[tuple[Any, ...]]:
    with engine.begin() as connection:
        generated.generate(connection, seed)
    return rows(
        engine,
        "select signal, subject_key, value, evidence from generated_signal"
        ' order by signal, subject_key collate "C"',
    )


def test_every_lot_gets_a_restrictive_a_collusion_and_a_price_signal(loaded: Engine) -> None:
    signals = generate(loaded)

    lots = {
        key
        for (key,) in rows(
            loaded,
            "select t.notice_number || ':' || l.number"
            " from lot l join tender t on t.id = l.tender_id",
        )
    }
    assert lots
    by_signal: dict[str, set[str]] = {}
    for signal, key, _value, _evidence in signals:
        by_signal.setdefault(signal, set()).add(key)
    assert by_signal[generated.RESTRICTIVE_REQUIREMENTS] == lots
    assert by_signal[generated.PRICE_DEVIATION] == lots
    collusion = by_signal.get(generated.TIGHT_OFFER_SPREAD, set()) | by_signal.get(
        generated.BIDDERS_STAYED_AWAY, set()
    )
    assert collusion == lots
    assert not by_signal.get(generated.TIGHT_OFFER_SPREAD, set()) & by_signal.get(
        generated.BIDDERS_STAYED_AWAY, set()
    )


def test_a_possible_link_only_for_pairs_whose_supplier_may_receive_a_risk_score(
    loaded: Engine,
) -> None:
    generate(loaded)

    pairs = {
        f"{buyer}:{supplier}"
        for buyer, supplier, sole_trader in rows(
            loaded,
            "select distinct c.buyer_id, c.supplier_id, s.is_sole_trader"
            " from contract c join supplier s on s.id = c.supplier_id",
        )
        if may_receive_a_risk_score(supplier, sole_trader)
    }
    linked = {
        key
        for (key,) in rows(
            loaded,
            "select subject_key from generated_signal where signal = :s",
            s=generated.POSSIBLE_LINK,
        )
    }
    assert pairs
    assert linked == pairs


def test_the_same_seed_gives_the_same_signals_and_another_seed_others(loaded: Engine) -> None:
    first = generate(loaded)

    assert generate(loaded) == first
    assert generate(loaded, seed=7) != first


def test_every_tender_gets_scores_in_the_generated_families_and_each_result_says_generated(
    loaded: Engine,
) -> None:
    generate(loaded)
    pipeline.rescore(loaded)

    tenders = {tender for (tender,) in rows(loaded, "select id::text from tender")}
    for family in ("restrictive_specification", "collusion", "price_anomaly"):
        scored = rows(
            loaded,
            "select subject_id from risk_score where subject_type = 'tender' and family = :f"
            " and score is not null",
            f=family,
        )
        assert {subject for (subject,) in scored} == tenders, family
    results = rows(
        loaded,
        "select indicator_id, evidence ->> 'generated' from indicator_result"
        " where indicator_id = any(:ids)",
        ids=[indicator.id for indicator in GENERATED],
    )
    # Every generated indicator has results, but the recorded Lots may have no single offer.
    assert {indicator for indicator, _ in results} >= {i.id for i in GENERATED} - {
        generated.BIDDERS_STAYED_AWAY
    }
    assert {flag for _, flag in results} == {"true"}
    contract_results = rows(
        loaded,
        "select count(*) from indicator_result where indicator_id = :i",
        i=generated.POSSIBLE_LINK,
    )
    assert contract_results[0][0] > 0


def test_clearing_removes_every_generated_signal_result_and_score(loaded: Engine) -> None:
    generate(loaded)
    pipeline.rescore(loaded)

    with loaded.begin() as connection:
        generated.clear(connection)
    pipeline.rescore(loaded)

    assert rows(loaded, "select count(*) from generated_signal") == [(0,)]
    assert rows(
        loaded,
        "select count(*) from indicator_result where indicator_id like 'generated_%'",
    ) == [(0,)]
    assert rows(
        loaded,
        "select count(*) from risk_score where family in"
        " ('restrictive_specification', 'collusion', 'price_anomaly')",
    ) == [(0,)]
