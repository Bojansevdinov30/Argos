"""Hand-written Risk Indicator results, scored by the pipeline's own scorer: for the tests
of the ranked lists, whose ties and lists longer than a page need more subjects, and finer
control over their results, than the recorded records give.

Each result is a row as the indicator engine writes it, without its evidence, which no list
shows. The Risk Scores are then computed from every result in the database by
`pipeline.scorer`, as a pipeline run computes them. Buyers and Suppliers are written as the
normaliser writes them; a Tender needs a snapshot, so the tests use recorded notices for
Tenders.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Connection, Engine, insert

from db.schema import buyer, indicator_result, pipeline_run, risk_score, supplier
from pipeline import scorer
from pipeline.catalogue import (
    BY_ID,
    CATALOGUE,
    CATALOGUE_VERSION,
    NO_DATA,
    REPEATED_SINGLE_BIDDER,
    SINGLE_OFFER,
    State,
)


@dataclass(frozen=True)
class Result:
    """One Risk Indicator result, and the subjects it counts for."""

    indicator_id: str
    subject_key: str
    state: State
    tender_id: UUID | None = None
    buyer_id: str | None = None
    supplier_id: str | None = None


def lot(tender_id: str, number: int, state: State) -> Result:
    """A single_offer result of one Lot of the Tender."""
    return Result(SINGLE_OFFER.id, f"{tender_id}:{number}", state, tender_id=UUID(tender_id))


def pair(buyer_id: str, supplier_id: str, state: State) -> Result:
    """A repeated_single_bidder result of one Buyer–Supplier pair."""
    return Result(
        REPEATED_SINGLE_BIDDER.id,
        f"{buyer_id}:{supplier_id}",
        state,
        buyer_id=buyer_id,
        supplier_id=supplier_id,
    )


def add_buyers(engine: Engine, *ids: str) -> None:
    """Buyers of these ids, each named "Buyer {id}" in the city "City {id}"."""
    with engine.begin() as connection:
        connection.execute(
            insert(buyer),
            [{"id": i, "name": f"Buyer {i}", "city": f"City {i}"} for i in ids],
        )


def add_supplier(engine: Engine, supplier_id: str, *, is_sole_trader: bool = False) -> None:
    """A domestic Supplier of this id, named "Supplier {id}"."""
    with engine.begin() as connection:
        connection.execute(
            insert(supplier).values(
                id=supplier_id,
                name=f"Supplier {supplier_id}",
                city="Скопје",
                is_sole_trader=is_sole_trader,
                is_foreign=False,
            )
        )


def score(engine: Engine, *results: Result) -> int:
    """Add the results in a new pipeline run, and score every result as the run does.
    Returns the run's id."""
    with engine.begin() as connection:
        run_id = _new_run(connection)
        if results:
            connection.execute(insert(indicator_result), [_row(r, run_id) for r in results])
        scorer.score(connection, run_id, CATALOGUE)
    return run_id


def write_scores(
    engine: Engine, subject_type: str, subject_id: str, scores: dict[str, tuple[float, float]]
) -> None:
    """Risk Score rows of one subject, by family, as (score, coverage), in a new pipeline run
    of their own: for the states the scorer of this catalogue cannot leave, such as a
    subject with two families, or one it must never leave."""
    with engine.begin() as connection:
        run_id = _new_run(connection)
        connection.execute(
            insert(risk_score),
            [
                {
                    "subject_type": subject_type,
                    "subject_id": subject_id,
                    "family": family,
                    "score": value,
                    "coverage": coverage,
                    "weights_version": CATALOGUE_VERSION,
                    "run_id": run_id,
                }
                for family, (value, coverage) in scores.items()
            ],
        )


def _new_run(connection: Connection) -> int:
    """A new pipeline run's id."""
    return int(
        connection.execute(
            insert(pipeline_run).values(started_at=datetime.now(UTC)).returning(pipeline_run.c.id)
        ).scalar_one()
    )


def _row(result: Result, run_id: int) -> dict[str, object]:
    indicator = BY_ID[result.indicator_id]
    has_data = result.state != NO_DATA
    return {
        "indicator_id": indicator.id,
        "subject_key": result.subject_key,
        "family": indicator.family,
        "level": indicator.level,
        "state": result.state,
        "value": None,
        "is_absolute": indicator.is_absolute,
        "has_data": has_data,
        "no_data_reason": None if has_data else indicator.no_data_reasons[0].code,
        "tender_id": result.tender_id,
        "buyer_id": result.buyer_id,
        "supplier_id": result.supplier_id,
        "evidence": {},
        "run_id": run_id,
        "catalogue_version": CATALOGUE_VERSION,
    }
