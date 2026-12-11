"""Seam 2, meta: how fresh the data behind the app is."""

from datetime import UTC, datetime

import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

import pipeline


def test_before_any_pipeline_run_there_is_no_freshness_to_report(signed_in: TestClient) -> None:
    response = signed_in.get("/api/meta/freshness")

    assert response.status_code == 200
    assert response.json() == {"last_pipeline_run_finished_at": None}


def test_freshness_is_when_the_last_pipeline_run_finished(
    database: Engine, signed_in: TestClient
) -> None:
    with time_machine.travel(datetime(2026, 12, 10, 3, 0, tzinfo=UTC), tick=False):
        pipeline.run(database)
    with time_machine.travel(datetime(2026, 12, 11, 3, 0, tzinfo=UTC), tick=False):
        pipeline.run(database)

    finished_at = signed_in.get("/api/meta/freshness").json()["last_pipeline_run_finished_at"]

    assert datetime.fromisoformat(finished_at) == datetime(2026, 12, 11, 3, 0, tzinfo=UTC)
