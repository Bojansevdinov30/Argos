"""The experimental model: the Buyer–Supplier graph of Awards, with the GNN's scores.

Every Buyer–Supplier pair with a Contract is one link of the graph, with its Contracts and
their value. Where the experimental GNN (pipeline/gnn) has scored a pair, its link carries
the score: the probability of the Award given the rest of the graph, so a low score marks
an unexpected Award link, for review. It is an experimental model on limited data, not a
Risk Score, and never a verdict (ADR-0001). A pair whose Supplier may not receive a Risk
Score (one that could be a natural person) is never scored.

The scores live in `model_score` once the GNN has written them there. Until that table
exists, every link comes without a score.
"""

from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Connection, func, select, text

from api import paths
from api.database import DatabaseConnection
from api.values import amount, utc
from db.schema import buyer, contract, supplier
from pipeline.catalogue import may_receive_a_risk_score

router = APIRouter(prefix=f"{paths.API}/models")

MODEL = "gnn_award_link"


class GraphBuyer(BaseModel):
    id: str
    name: str
    city: str | None


class GraphSupplier(BaseModel):
    id: str
    name: str
    city: str | None
    # False for a party that could be a natural person: its links are never scored.
    may_be_scored: bool


class AwardLink(BaseModel):
    """One Buyer–Supplier pair with at least one Contract."""

    buyer_id: str
    supplier_id: str
    contracts: int
    value_without_vat: float | None  # Denars, over the Contracts that state it
    # The GNN's probability of this Award given the rest of the graph, from 0 to 1; low is
    # unexpected. Null where the pair has no score.
    score: float | None
    rank_percentile: float | None
    evidence: dict[str, Any] | None  # The figures that explain the score


class ModelRun(BaseModel):
    """What the scores come from. Null when the model has not scored any pair yet."""

    model_version: str | None
    computed_at: datetime | None
    scored_links: int
    metrics: dict[str, Any] | None  # E.g. the test AUC and average precision


class AwardGraph(BaseModel):
    model: ModelRun | None
    buyers: list[GraphBuyer]
    suppliers: list[GraphSupplier]
    links: list[AwardLink]


@router.get("/award-links")
def award_links(connection: DatabaseConnection) -> AwardGraph:
    """Every Buyer–Supplier pair with a Contract, as the links of a graph of Buyers and
    Suppliers, with the experimental GNN's score where it has one."""
    pairs = connection.execute(
        select(
            contract.c.buyer_id,
            contract.c.supplier_id,
            func.count().label("contracts"),
            func.sum(contract.c.value_without_vat).label("value"),
        )
        .group_by(contract.c.buyer_id, contract.c.supplier_id)
        .order_by(contract.c.buyer_id, contract.c.supplier_id)
    ).all()
    buyer_ids = {row.buyer_id for row in pairs}
    supplier_ids = {row.supplier_id for row in pairs}
    buyers = connection.execute(
        select(buyer.c.id, buyer.c.name, buyer.c.city)
        .where(buyer.c.id.in_(buyer_ids))
        .order_by(buyer.c.id)
    ).all()
    suppliers = connection.execute(
        select(supplier.c.id, supplier.c.name, supplier.c.city, supplier.c.is_sole_trader)
        .where(supplier.c.id.in_(supplier_ids))
        .order_by(supplier.c.id)
    ).all()
    may_be_scored = {
        row.id: may_receive_a_risk_score(row.id, row.is_sole_trader) for row in suppliers
    }
    scores, run = _scores(connection)

    links = []
    for row in pairs:
        scored = (
            scores.get((row.buyer_id, row.supplier_id)) if may_be_scored[row.supplier_id] else None
        )
        links.append(
            AwardLink(
                buyer_id=row.buyer_id,
                supplier_id=row.supplier_id,
                contracts=row.contracts,
                value_without_vat=amount(row.value),
                score=scored["score"] if scored else None,
                rank_percentile=scored["rank_percentile"] if scored else None,
                evidence=scored["evidence"] if scored else None,
            )
        )
    return AwardGraph(
        model=run,
        buyers=[GraphBuyer(id=row.id, name=row.name, city=row.city) for row in buyers],
        suppliers=[
            GraphSupplier(
                id=row.id, name=row.name, city=row.city, may_be_scored=may_be_scored[row.id]
            )
            for row in suppliers
        ],
        links=links,
    )


def _scores(
    connection: Connection,
) -> tuple[dict[tuple[str, str], dict[str, Any]], ModelRun | None]:
    """The GNN's scores by (buyer_id, supplier_id), and what they come from; none until the
    `model_score` table exists and holds the model's rows."""
    if connection.execute(text("select to_regclass('model_score')")).scalar() is None:
        return {}, None
    rows = connection.execute(
        text(
            "select buyer_id, supplier_id, score, rank_percentile, evidence, model_version,"
            " computed_at from model_score where model = :model"
        ),
        {"model": MODEL},
    ).all()
    if not rows:
        return {}, None
    scores = {
        (row.buyer_id, row.supplier_id): {
            "score": float(row.score),
            "rank_percentile": float(row.rank_percentile)
            if row.rank_percentile is not None
            else None,
            "evidence": row.evidence,
        }
        for row in rows
    }
    latest = max(rows, key=lambda row: row.computed_at)
    metrics = (
        (latest.evidence or {}).get("model_metrics") if isinstance(latest.evidence, dict) else None
    )
    return scores, ModelRun(
        model_version=str(latest.model_version) if latest.model_version is not None else None,
        computed_at=utc(latest.computed_at),
        scored_links=len(rows),
        metrics=metrics,
    )
