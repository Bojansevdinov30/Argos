"""The test harness every test shares.

Each test run creates its own throwaway database on the Postgres server named by
TEST_DATABASE_URL (or else DATABASE_URL, both read from `.env` locally), migrates it
to head, and drops it when the run ends. Tests never use a mock of the database.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine

from api.settings import Settings
from db import load_env, open_engine, sqlalchemy_url
from tests.support.app import ACCESS_CODE, make_settings, open_client
from tests.support.databases import empty_all_tables, throwaway_database, upgrade

load_env()


@pytest.fixture(scope="session")
def postgres_server() -> URL:
    """The Postgres server the throwaway databases are created on."""
    url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        pytest.fail(
            "Tests need a Postgres server: set DATABASE_URL (or TEST_DATABASE_URL) in .env. "
            "See README.md.",
            pytrace=False,
        )
    return sqlalchemy_url(url)


@pytest.fixture(scope="session")
def throwaway_database_url(postgres_server: URL) -> Iterator[URL]:
    """This run's throwaway database, migrated to head."""
    with throwaway_database(postgres_server) as url:
        with open_engine(url) as engine:
            upgrade(engine)
        yield url


@pytest.fixture(scope="session")
def _engine(throwaway_database_url: URL) -> Iterator[Engine]:
    with open_engine(throwaway_database_url) as engine:
        yield engine


@pytest.fixture
def database(_engine: Engine) -> Engine:
    """The run's database, emptied of every row earlier tests wrote."""
    empty_all_tables(_engine)
    return _engine


@pytest.fixture
def empty_database(postgres_server: URL) -> Iterator[Engine]:
    """A database of its own with nothing in it, not even migrations."""
    with throwaway_database(postgres_server) as url, open_engine(url) as engine:
        yield engine


@pytest.fixture(scope="session")
def web_dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A stand-in for the built web app, so API tests don't need `npm run build`."""
    dist = tmp_path_factory.mktemp("web_dist")
    (dist / "index.html").write_text(
        '<!doctype html><html lang="mk"><title>Argos</title><div id="root"></div></html>',
        encoding="utf-8",
    )
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log('Argos')", encoding="utf-8")
    return dist


@pytest.fixture
def settings(database: Engine, throwaway_database_url: URL, web_dist: Path) -> Settings:
    """The service's settings for this test, against the run's (emptied) database."""
    return make_settings(throwaway_database_url, web_dist)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """A visitor without a session."""
    with open_client(settings) as client:
        yield client


@pytest.fixture
def signed_in(client: TestClient) -> TestClient:
    """A visitor who entered the right access code."""
    response = client.post("/api/session", json={"code": ACCESS_CODE})
    assert response.status_code == 204, response.text
    return client
