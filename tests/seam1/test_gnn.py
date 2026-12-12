"""Seam 1, the experimental GNN (pipeline/gnn): the graph it builds from what a pipeline run
stored, and a CPU smoke run of its cross-fitted scoring.

Every recorded Contract record and Direct Purchases page is loaded and run through the
pipeline; the graph's nodes and edges are then checked against the tables with SQL.
Skipped where the `ml` dependency group isn't installed (`uv sync --group ml`), as in CI.
"""

import time

import pytest
from sqlalchemy import Engine

pytest.importorskip("torch_geometric")

from pipeline.gnn import data as gnn_data
from pipeline.gnn import train
from pipeline.gnn.graph import (
    AWARDED,
    BUYER,
    BUYS_IN,
    CO_BID,
    DIRECT_PURCHASE,
    EDGE_DIMS,
    LOST_BID,
    SUPPLIER,
    _settlement,
    _street,
    award_pairs,
    build_graph,
    reverse,
    vocabulary,
)
from tests.support import contracts, direct_purchases
from tests.support.databases import rows


@pytest.fixture
def loaded(database: Engine) -> gnn_data.Procurement:
    contracts.load(database)
    direct_purchases.load(database)
    return gnn_data.load(database)


def edge_pairs(graph: object, edge_type: tuple[str, str, str]) -> set[tuple[str, str]]:
    data = graph.data  # type: ignore[attr-defined]
    vocab = graph.vocabulary  # type: ignore[attr-defined]
    ids = {BUYER: vocab.buyer_ids, SUPPLIER: vocab.supplier_ids}
    src, dst = data[edge_type].edge_index.tolist()
    return {(ids[edge_type[0]][s], ids[edge_type[2]][d]) for s, d in zip(src, dst, strict=True)}


def test_a_node_per_buyer_and_supplier_and_an_award_edge_per_pair(
    database: Engine, loaded: gnn_data.Procurement
) -> None:
    graph = build_graph(loaded)

    [(buyers, suppliers)] = rows(
        database, "select (select count(*) from buyer), (select count(*) from supplier)"
    )
    assert graph.data[BUYER].x.shape[0] == buyers > 0
    assert graph.data[SUPPLIER].x.shape[0] == suppliers > 0
    expected = set(rows(database, "select distinct buyer_id, supplier_id from contract"))
    assert edge_pairs(graph, AWARDED) == expected
    assert graph.award_pairs == expected
    # Every edge type carries its features, and messages flow both ways.
    assert graph.data[AWARDED].edge_attr.shape == (len(expected), EDGE_DIMS[AWARDED])
    assert {(s, b) for b, s in expected} == edge_pairs(graph, reverse(AWARDED))


def test_lost_bid_edges_join_a_buyer_to_bidders_that_won_none_of_its_tender(
    database: Engine, loaded: gnn_data.Procurement
) -> None:
    graph = build_graph(loaded)

    expected = set(
        rows(
            database,
            "select distinct c.buyer_id, p.supplier_id from bidder p"
            " join contract c on c.id = p.contract_id"
            " where p.role = 'bidder' and not exists ("
            "   select 1 from contract w"
            "   where w.notice_number = c.notice_number and w.supplier_id = p.supplier_id)",
        )
    )
    assert expected, "the recordings should hold a Bidder that lost"
    assert edge_pairs(graph, LOST_BID) == expected


def test_co_bid_and_direct_purchase_edges_match_the_tables(
    database: Engine, loaded: gnn_data.Procurement
) -> None:
    graph = build_graph(loaded)

    co_bid = edge_pairs(graph, CO_BID)
    assert co_bid, "the recordings should hold a Tender with several Bidders"
    assert all((b, a) in co_bid for a, b in co_bid)
    purchases = set(
        rows(
            database,
            "select distinct buyer_id, supplier_id from direct_purchase"
            " where supplier_id is not null",
        )
    )
    assert edge_pairs(graph, DIRECT_PURCHASE) == purchases


def test_a_held_out_pair_leaves_no_trace_of_its_tenders(loaded: gnn_data.Procurement) -> None:
    pair = award_pairs(loaded)[0]
    buyer, supplier = pair

    graph = build_graph(loaded, held_out=frozenset({pair}))

    assert pair not in edge_pairs(graph, AWARDED)
    assert pair not in graph.award_pairs
    notices = {c.notice_number for c in loaded.contracts if (c.buyer_id, c.supplier_id) == pair}
    # The Supplier's bids in those Tenders are gone too, so no lost_bid edge stands in.
    other_tenders = {
        c.notice_number
        for c in loaded.contracts
        if c.buyer_id == buyer and c.notice_number not in notices
        for p in loaded.parties
        if p.contract_id == c.id and p.supplier_id == supplier
    }
    if not other_tenders:
        assert pair not in edge_pairs(graph, LOST_BID)


def test_cross_fitting_scores_every_award_pair_the_same_way_twice(
    loaded: gnn_data.Procurement,
) -> None:
    settings = train.Settings(folds=2, views=2, epochs=3, patience=2, hidden=16)

    started = time.monotonic()
    first = train.cross_fit(loaded, settings)
    assert time.monotonic() - started < 60
    second = train.cross_fit(loaded, settings)

    assert [(s.buyer_id, s.supplier_id) for s in first.scores] == award_pairs(loaded)
    assert all(0 <= s.score <= 1 for s in first.scores)
    assert [s.score for s in first.scores] == [s.score for s in second.scores]
    assert 0 <= first.metrics["auc"] <= 1


def test_negatives_take_both_ends_from_the_batchs_positives_and_are_never_awards(
    loaded: gnn_data.Procurement,
) -> None:
    """In-batch negatives: a Supplier known only from held-out Contracts is as common among
    negatives as among positives, so the traces of a hold-out don't give the label away."""
    import numpy as np

    vocab = vocabulary(loaded)
    pairs = award_pairs(loaded)
    settings = train.Settings()

    batch = train._with_negatives(
        pairs, vocab, frozenset(pairs), np.random.default_rng(1), settings
    )

    positives = batch.labels == 1
    assert positives.sum() == len(pairs)
    negatives = ~positives
    assert negatives.any()
    assert set(batch.buyers[negatives]) <= set(batch.buyers[positives])
    assert set(batch.suppliers[negatives]) <= set(batch.suppliers[positives])
    names = {
        (vocab.buyer_ids[b], vocab.supplier_ids[s])
        for b, s in zip(batch.buyers[negatives], batch.suppliers[negatives], strict=True)
    }
    assert not names & set(pairs)


def test_a_city_names_its_settlement_and_a_placeholder_address_links_no_one() -> None:
    assert _settlement("Скопје - Карпош") == _settlement("СКОПЈЕ ЦЕНТАР") == "скопје"
    assert _settlement("Ченто-Скопје") == "скопје"
    assert _settlement("с. Умин Дол - Куманово") == "умин дол"
    assert _settlement("Битола") == "битола"
    assert _settlement(None) == ""
    assert _street("ул. Партизанска бб") == ""
    assert _street("без уличен систем") == ""
    assert _street("бул. Партизански одреди 70") == _street("Партизански одреди 70")


def test_a_tender_whose_every_contract_is_held_out_leaves_the_buyers_markets(
    loaded: gnn_data.Procurement,
) -> None:
    from dataclasses import replace

    contract = loaded.contracts[0]
    pair = (contract.buyer_id, contract.supplier_id)
    market = gnn_data.TenderMarket(contract.notice_number, contract.buyer_id, "99", "Goods")
    data = replace(loaded, tenders=(*loaded.tenders, market))
    vocab = vocabulary(data)

    def buyer_market_edges(graph: object) -> set[tuple[str, str]]:
        g = graph.data  # type: ignore[attr-defined]
        src, dst = g[BUYS_IN].edge_index.tolist()
        return {(vocab.buyer_ids[s], vocab.markets[d]) for s, d in zip(src, dst, strict=True)}

    assert (contract.buyer_id, "99") in buyer_market_edges(build_graph(data, vocab=vocab))
    held = frozenset(
        (c.buyer_id, c.supplier_id)
        for c in data.contracts
        if c.notice_number == contract.notice_number
    ) | {pair}
    assert (contract.buyer_id, "99") not in buyer_market_edges(
        build_graph(data, held_out=held, vocab=vocab)
    )
