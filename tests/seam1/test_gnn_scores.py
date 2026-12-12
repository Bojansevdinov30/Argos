"""Seam 1, the GNN's scores as `model_score` rows (pipeline/gnn/scores.py): which pairs get
one, the evidence the graph page states, and a run replacing the model's rows.

Skipped where the `ml` dependency group isn't installed (`uv sync --group ml`), as in CI.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, text

pytest.importorskip("torch_geometric")

from pipeline.catalogue import may_receive_a_risk_score
from pipeline.gnn import data as gnn_data
from pipeline.gnn import scores, train
from pipeline.gnn.graph import award_pairs
from tests.support import contracts, direct_purchases

PROVENANCE = scores.Provenance(
    data_version="ab" * 32, code_version="c0ffee", computed_at=datetime(2026, 12, 12, tzinfo=UTC)
)
METRICS = {"auc": 0.71, "average_precision": 0.68, "baseline_auc": 0.6, "pairs": 3.0}


@pytest.fixture
def loaded(database: Engine) -> gnn_data.Procurement:
    contracts.load(database)
    direct_purchases.load(database)
    return gnn_data.load(database)


def made_up_result(data: gnn_data.Procurement) -> train.Result:
    """A score per Award pair without training: the pair's rank, scaled to 0–1."""
    pairs = award_pairs(data)
    return train.Result(
        scores=[
            train.PairScore(buyer, supplier, (i + 1) / (len(pairs) + 1), fold=i % 2)
            for i, (buyer, supplier) in enumerate(pairs)
        ],
        metrics=METRICS,
        settings=train.Settings(seed=7),
    )


def test_the_lowest_score_is_the_most_unexpected_and_equal_scores_rank_together() -> None:
    assert scores._rank_percentiles([0.9, 0.1, 0.5, 0.5]) == pytest.approx(
        [0.0, 100.0, 100 / 3, 100 / 3]
    )
    assert scores._rank_percentiles([0.4]) == [100.0]
    assert scores._rank_percentiles([]) == []


def test_only_pairs_whose_supplier_may_receive_a_risk_score_get_a_row(
    loaded: gnn_data.Procurement,
) -> None:
    rows = scores.rows(loaded, made_up_result(loaded), PROVENANCE)

    suppliers = {s.id: s for s in loaded.suppliers}
    expected = [
        f"{buyer}:{supplier}"
        for buyer, supplier in award_pairs(loaded)
        if may_receive_a_risk_score(supplier, suppliers[supplier].is_sole_trader)
    ]
    assert [row["subject_id"] for row in rows] == expected
    assert len(expected) < len(award_pairs(loaded))  # The recordings have a foreign Bidder
    assert {row["seed"] for row in rows} == {7}
    assert all(row["evidence"]["model_metrics"] == METRICS for row in rows)
    assert max(row["rank_percentile"] for row in rows) == 100.0
    assert min(row["rank_percentile"] for row in rows) == 0.0


def test_the_evidence_matches_the_tables(database: Engine, loaded: gnn_data.Procurement) -> None:
    rows = scores.rows(loaded, made_up_result(loaded), PROVENANCE)

    with database.connect() as connection:
        for row in rows:
            buyer, supplier = row["buyer_id"], row["supplier_id"]
            evidence = row["evidence"]
            figures = connection.execute(
                text(
                    """
                    select
                      (select count(*) from contract where buyer_id = :b and supplier_id = :s),
                      (select count(distinct buyer_id) from contract
                        where supplier_id = :s and buyer_id <> :b),
                      (select count(distinct supplier_id) from contract
                        where buyer_id = :b and supplier_id <> :s),
                      (select count(*) from direct_purchase
                        where buyer_id = :b and supplier_id = :s)
                    """
                ),
                {"b": buyer, "s": supplier},
            ).one()
            assert (
                evidence["contracts"],
                evidence["supplier_other_buyers"],
                evidence["buyer_other_suppliers"],
                evidence["direct_purchases"],
            ) == tuple(figures)
            assert evidence["cobid_with_buyer_suppliers"] <= evidence["buyer_other_suppliers"]
            assert isinstance(evidence["same_city"], bool)
            assert evidence["lost_tenders_at_buyer"] >= 0


def test_a_run_replaces_the_models_rows(database: Engine, loaded: gnn_data.Procurement) -> None:
    rows = scores.rows(loaded, made_up_result(loaded), PROVENANCE)
    with database.begin() as connection:
        scores.write(connection, rows)
    with database.begin() as connection:
        scores.write(connection, rows[:1])

    with database.connect() as connection:
        stored = connection.execute(
            text("select subject_id, data_version, code_version from model_score")
        ).all()
    assert stored == [(rows[0]["subject_id"], "ab" * 32, "c0ffee")]


def test_a_small_cpu_run_writes_a_row_per_eligible_pair(
    database: Engine, loaded: gnn_data.Procurement
) -> None:
    settings = train.Settings(folds=2, views=2, epochs=3, patience=2, hidden=16)
    result = train.cross_fit(loaded, settings)

    rows = scores.rows(loaded, result, scores.provenance(database))
    with database.begin() as connection:
        scores.write(connection, rows)

    with database.connect() as connection:
        stored = connection.execute(
            text("select count(*), min(score), max(score) from model_score")
        ).one()
    assert stored[0] == len(rows) > 0
    assert 0 <= stored[1] <= stored[2] <= 1
