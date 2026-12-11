"""Seam 1, the pipeline: what a run leaves in the database.

Pattern for every Seam 1 test: feed the pipeline its input (recorded raw responses
from tests/fixtures, through tests/support/portal.py), run it through its public entry
point, then check the database state it leaves behind.
"""

from datetime import UTC, datetime

import time_machine
from sqlalchemy import Engine, text

import pipeline

NIGHT_OF_11_DECEMBER = datetime(2026, 12, 11, 3, 0, tzinfo=UTC)


def test_a_pipeline_run_is_recorded_with_its_start_and_finish(database: Engine) -> None:
    with time_machine.travel(NIGHT_OF_11_DECEMBER, tick=False):
        run_id = pipeline.run(database)

    with database.connect() as connection:
        runs = connection.execute(text("select id, started_at, finished_at from pipeline_run"))
        assert runs.all() == [(run_id, NIGHT_OF_11_DECEMBER, NIGHT_OF_11_DECEMBER)]
