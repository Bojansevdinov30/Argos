"""The one Postgres database every area shares: its connection, schema and migrations.

The schema is owned jointly by the scraper, pipeline and API lanes. Change it only
through an Alembic migration in db/migrations (see README.md).

Every area also reads its configuration here, from the environment or else from the
repo's git-ignored `.env` file.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import URL, Engine, create_engine, make_url

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_env() -> None:
    """Load the repo's `.env` into the environment. Variables already set win."""
    load_dotenv(REPO_ROOT / ".env")


def required_env(name: str) -> str:
    """An environment variable that must be set, from the environment or else `.env`."""
    load_env()
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env (see README.md).")
    return value


def database_url() -> URL:
    """The database named by DATABASE_URL."""
    return sqlalchemy_url(required_env("DATABASE_URL"))


def sqlalchemy_url(url: str | URL) -> URL:
    """The URL with the psycopg (v3) driver, whichever Postgres scheme it was written with."""
    parsed = make_url(url)
    if parsed.drivername in ("postgres", "postgresql"):
        parsed = parsed.set(drivername="postgresql+psycopg")
    return parsed


def make_engine(url: str | URL, **options: Any) -> Engine:
    # psycopg prepares a query on its connection once the query has run five times.
    # Supabase's transaction pooler (port 6543) passes connections between clients,
    # which breaks prepared statements, so never prepare: every connection mode works.
    return create_engine(
        sqlalchemy_url(url),
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None},
        **options,
    )


@contextmanager
def open_engine(url: str | URL, **options: Any) -> Iterator[Engine]:
    """An engine for the length of a `with` block, which closes its connections at the end."""
    engine = make_engine(url, **options)
    try:
        yield engine
    finally:
        engine.dispose()
