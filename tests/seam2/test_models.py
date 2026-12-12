"""Seam 2, the experimental model: the graph of Buyers and Suppliers the graph page draws."""

import json

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.support import contracts
from tests.support.contracts import case

TOZ_MK = "5774969"  # The Supplier of notice 18085/2026


def test_every_buyer_supplier_pair_with_a_contract_is_a_link_of_the_graph(
    database: Engine, client: TestClient
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    response = client.get("/api/models/award-links")

    assert response.status_code == 200
    graph = response.json()
    assert graph["model"] is None  # No model_score rows: the graph shows the Awards only
    buyers = {buyer["id"] for buyer in graph["buyers"]}
    suppliers = {supplier["id"]: supplier for supplier in graph["suppliers"]}
    assert graph["links"]
    for link in graph["links"]:
        assert link["buyer_id"] in buyers
        assert link["supplier_id"] in suppliers
        assert link["contracts"] >= 1
        assert link["score"] is None
        assert link["evidence"] is None
    assert len({(link["buyer_id"], link["supplier_id"]) for link in graph["links"]}) == len(
        graph["links"]
    )
    toz = suppliers[TOZ_MK]
    assert toz["name"] == "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје"
    assert toz["may_be_scored"] is True
    [toz_link] = [link for link in graph["links"] if link["supplier_id"] == TOZ_MK]
    assert toz_link["contracts"] == 1
    assert toz_link["value_without_vat"] == 2202835.0


def test_an_empty_database_gives_an_empty_graph(database: Engine, client: TestClient) -> None:
    graph = client.get("/api/models/award-links").json()

    assert graph == {"model": None, "buyers": [], "suppliers": [], "links": []}


def test_the_graph_is_sent_compressed(database: Engine, client: TestClient) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    response = client.get("/api/models/award-links", headers={"Accept-Encoding": "gzip"})

    assert response.headers.get("content-encoding") == "gzip"


def test_a_scored_pair_carries_its_score_evidence_and_the_runs_metrics(
    database: Engine, client: TestClient
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))
    with database.begin() as connection:
        buyer_id = connection.execute(
            text("select buyer_id from contract where supplier_id = :s"), {"s": TOZ_MK}
        ).scalar_one()
        connection.execute(
            text(
                """
                insert into model_score (model, subject_id, subject_level, model_version,
                  buyer_id, supplier_id, score, rank_percentile, evidence, seed, computed_at)
                values ('gnn_award_link', :key, 'buyer_supplier_pair', '1', :b, :s, 0.04, 100,
                  cast(:evidence as jsonb), 7, '2026-12-12T18:00:00Z')
                """
            ),
            {
                "key": f"{buyer_id}:{TOZ_MK}",
                "b": buyer_id,
                "s": TOZ_MK,
                "evidence": json.dumps(
                    {"contracts": 1, "same_city": True, "model_metrics": {"auc": 0.71}}
                ),
            },
        )

    graph = client.get("/api/models/award-links").json()

    assert graph["model"] == {
        "model_version": "1",
        "computed_at": "2026-12-12T18:00:00Z",
        "scored_links": 1,
        "metrics": {"auc": 0.71},
    }
    [scored] = [link for link in graph["links"] if link["score"] is not None]
    assert scored["supplier_id"] == TOZ_MK
    assert scored["score"] == 0.04
    assert scored["rank_percentile"] == 100
    assert scored["evidence"]["same_city"] is True
