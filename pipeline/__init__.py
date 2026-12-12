"""The pipeline: raw snapshots to core tables, Risk Indicators and Risk Scores.

`run` is its public entry point. Its steps, in one transaction:
- the normaliser turns the snapshots of notices, Contracts, Direct Purchases, Annexes,
  realized Contracts and cancellations into the core tables;
- the indicator engine computes every Risk Indicator of the code catalogue
  (`pipeline.catalogue`) into `indicator_result`, under the run's id;
- the scorer turns those results into the Risk Scores of `risk_score`.

Only the latest run's results and scores are kept. Because the steps share a transaction,
a reader sees the previous run's core tables, results and scores, or this run's, never a
mix. A later ticket adds the entity resolver.
"""

from datetime import UTC, datetime

from sqlalchemy import Engine, insert, update

from db.schema import pipeline_run
from pipeline.catalogue import CATALOGUE
from pipeline.indicators import compute_indicators
from pipeline.normaliser import normalise
from pipeline.scorer import score


def run(engine: Engine) -> int:
    """Run the pipeline once and record the run. Returns the run's id.

    The run gets its `finished_at` only once every step has succeeded.
    """
    with engine.begin() as connection:
        run_id: int = connection.execute(
            insert(pipeline_run).values(started_at=datetime.now(UTC)).returning(pipeline_run.c.id)
        ).scalar_one()

    with engine.begin() as connection:
        normalise(connection)
        compute_indicators(connection, run_id, CATALOGUE)
        score(connection, run_id, CATALOGUE)

    with engine.begin() as connection:
        connection.execute(
            update(pipeline_run)
            .where(pipeline_run.c.id == run_id)
            .values(finished_at=datetime.now(UTC))
        )
    return run_id


def rescore(engine: Engine) -> int:
    """Recompute every Risk Indicator and Risk Score in a new run, without normalising the
    snapshots again: after the generated signals change (`pipeline.generated`). Returns the
    run's id."""
    with engine.begin() as connection:
        run_id: int = connection.execute(
            insert(pipeline_run).values(started_at=datetime.now(UTC)).returning(pipeline_run.c.id)
        ).scalar_one()
        compute_indicators(connection, run_id, CATALOGUE)
        score(connection, run_id, CATALOGUE)
        connection.execute(
            update(pipeline_run)
            .where(pipeline_run.c.id == run_id)
            .values(finished_at=datetime.now(UTC))
        )
    return run_id
