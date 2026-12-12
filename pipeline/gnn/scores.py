"""The GNN's scores as `model_score` rows: one per Award pair whose Supplier may receive a
Risk Score, with the evidence the graph page says in plain words.

A pair whose Supplier could be a natural person (keyed `x-` or `n-` and not a Sole Trader)
is never scored (ADR-0001). The evidence counts come from the whole loaded data, not from
a fold's graph, so what the page states is a fact about the records, whatever the model
saw. Each run replaces all of the model's rows in one transaction.
"""

import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, delete, insert, select

from db import REPO_ROOT
from db.schema import model_score, snapshot
from pipeline.catalogue import may_receive_a_risk_score
from pipeline.gnn.data import Procurement
from pipeline.gnn.graph import _settlement
from pipeline.gnn.train import Result

MODEL = "gnn_award_link"
MODEL_VERSION = "1"  # Bump when the model or its evidence changes meaning.
SUBJECT_LEVEL = "buyer_supplier_pair"


@dataclass(frozen=True)
class Provenance:
    """Where a run's scores come from, beside the seed in its settings."""

    data_version: str | None  # The snapshot log's chain head
    code_version: str | None  # The git commit
    computed_at: datetime


def rows(data: Procurement, result: Result, provenance: Provenance) -> list[dict[str, Any]]:
    """The `model_score` rows for a cross-fitting result on this data."""
    evidence = _Evidence(data)
    eligible = {s.id for s in data.suppliers if may_receive_a_risk_score(s.id, s.is_sole_trader)}
    scored = [s for s in result.scores if s.supplier_id in eligible]
    percentiles = _rank_percentiles([s.score for s in scored])
    metrics = dict(result.metrics)
    return [
        {
            "model": MODEL,
            "subject_id": f"{s.buyer_id}:{s.supplier_id}",
            "subject_level": SUBJECT_LEVEL,
            "model_version": MODEL_VERSION,
            "buyer_id": s.buyer_id,
            "supplier_id": s.supplier_id,
            "score": float(s.score),
            "rank_percentile": percentile,
            "evidence": evidence.of(s.buyer_id, s.supplier_id)
            | {"fold": s.fold}
            | {"model_metrics": metrics},
            "seed": result.settings.seed,
            "data_version": provenance.data_version,
            "code_version": provenance.code_version,
            "computed_at": provenance.computed_at,
        }
        for s, percentile in zip(scored, percentiles, strict=True)
    ]


def write(connection: Connection, score_rows: list[dict[str, Any]]) -> None:
    """Replace every row of the model with these, in the caller's transaction."""
    connection.execute(delete(model_score).where(model_score.c.model == MODEL))
    if score_rows:
        connection.execute(insert(model_score), score_rows)


def provenance(engine: Engine) -> Provenance:
    """The chain head of the snapshot log, the git commit, and now."""
    with engine.connect() as connection:
        head = connection.execute(
            select(snapshot.c.entry_hash).order_by(snapshot.c.id.desc()).limit(1)
        ).scalar()
    return Provenance(data_version=head, code_version=_git_commit(), computed_at=datetime.now(UTC))


def _git_commit() -> str | None:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return f"{commit}+dirty" if dirty else commit


def _rank_percentiles(scores: list[float]) -> list[float]:
    """For each score, the share of the others that are higher (more expected), 0 to 100:
    the lowest score gets 100, the highest 0, and equal scores the same."""
    if len(scores) <= 1:
        return [100.0 for _ in scores]
    ordered = sorted(scores)
    total = len(scores)
    higher: dict[float, int] = {}
    for index in range(total - 1, -1, -1):
        value = ordered[index]
        if value not in higher:
            # Every score after the last of this value's run is higher.
            last = index
            higher[value] = total - 1 - last
    return [100.0 * higher[score] / (total - 1) for score in scores]


class _Evidence:
    """The figures that explain a pair's score, from the whole loaded data."""

    def __init__(self, data: Procurement) -> None:
        self.contracts: dict[tuple[str, str], int] = defaultdict(int)
        self.value: dict[tuple[str, str], float] = defaultdict(float)
        self.buyers_of: dict[str, set[str]] = defaultdict(set)
        self.suppliers_of: dict[str, set[str]] = defaultdict(set)
        notice_of: dict[str, str] = {}
        buyer_of_notice: dict[str, str] = {}
        winners: dict[str, set[str]] = defaultdict(set)
        for c in data.contracts:
            pair = (c.buyer_id, c.supplier_id)
            self.contracts[pair] += 1
            self.value[pair] += c.value or 0.0
            self.buyers_of[c.supplier_id].add(c.buyer_id)
            self.suppliers_of[c.buyer_id].add(c.supplier_id)
            notice_of[c.id] = c.notice_number
            buyer_of_notice[c.notice_number] = c.buyer_id
            winners[c.notice_number].add(c.supplier_id)

        # Who took part in each Tender: its winners and its Bidders.
        bidders: dict[str, set[str]] = defaultdict(set)
        for party in data.parties:
            notice = notice_of.get(party.contract_id)
            if notice is not None and party.role == "bidder":
                bidders[notice].add(party.supplier_id)
        self.rivals: dict[str, set[str]] = defaultdict(set)
        self.lost: dict[tuple[str, str], int] = defaultdict(int)
        for notice in winners.keys() | bidders.keys():
            taking_part = winners[notice] | bidders[notice]
            for supplier_id in taking_part:
                self.rivals[supplier_id] |= taking_part - {supplier_id}
            buyer_id = buyer_of_notice.get(notice)
            if buyer_id is not None:
                for supplier_id in bidders[notice] - winners[notice]:
                    self.lost[(buyer_id, supplier_id)] += 1

        self.direct: dict[tuple[str, str], int] = defaultdict(int)
        for purchase in data.direct_purchases:
            self.direct[(purchase.buyer_id, purchase.supplier_id)] += 1
        self.buyer_city = {b.id: _settlement(b.city) for b in data.buyers}
        self.supplier_city = {s.id: _settlement(s.city) for s in data.suppliers}

    def of(self, buyer_id: str, supplier_id: str) -> dict[str, Any]:
        pair = (buyer_id, supplier_id)
        other_suppliers = self.suppliers_of[buyer_id] - {supplier_id}
        city = self.buyer_city.get(buyer_id, "")
        return {
            "contracts": self.contracts[pair],
            "value_with_vat": round(self.value[pair], 2),
            "supplier_other_buyers": len(self.buyers_of[supplier_id] - {buyer_id}),
            "buyer_other_suppliers": len(other_suppliers),
            "cobid_with_buyer_suppliers": len(self.rivals[supplier_id] & other_suppliers),
            "same_city": bool(city) and city == self.supplier_city.get(supplier_id, ""),
            "direct_purchases": self.direct[pair],
            "lost_tenders_at_buyer": self.lost[pair],
        }
