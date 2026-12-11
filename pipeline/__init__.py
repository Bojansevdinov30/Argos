"""The pipeline: raw snapshots to core tables, Risk Indicators and Risk Scores.

`run` is its public entry point. It has no steps yet: later tickets add the
normaliser, entity resolver, indicator engine and scorer, each writing its results
under the run's id.
"""

from datetime import UTC, datetime

from sqlalchemy import Engine, insert, update

from db.schema import pipeline_run


def run(engine: Engine) -> int:
    """Run the pipeline once and record the run. Returns the run's id.

    The run gets its `finished_at` only once every step has succeeded.
    """
    with engine.begin() as connection:
        run_id: int = connection.execute(
            insert(pipeline_run).values(started_at=datetime.now(UTC)).returning(pipeline_run.c.id)
        ).scalar_one()

    with engine.begin() as connection:
        connection.execute(
            update(pipeline_run)
            .where(pipeline_run.c.id == run_id)
            .values(finished_at=datetime.now(UTC))
        )
    return run_id
