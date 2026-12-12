"""Throwaway Postgres databases and migrations, for the test harness."""

import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Engine, inspect, text

from db import REPO_ROOT, open_engine

# Every database the harness creates starts with this, so CI can check that none are left behind.
THROWAWAY_PREFIX = "argos_test_"


@contextmanager
def throwaway_database(server: URL) -> Iterator[URL]:
    """Create an empty database on the server, yield its URL, and drop it afterwards."""
    name = f"{THROWAWAY_PREFIX}{uuid.uuid4().hex[:12]}"
    with open_engine(server.set(database="postgres"), isolation_level="AUTOCOMMIT") as admin:
        with admin.connect() as connection:
            connection.execute(text(f'create database "{name}"'))
        try:
            yield server.set(database=name)
        finally:
            with admin.connect() as connection:
                connection.execute(text(f'drop database if exists "{name}" with (force)'))


def _alembic_config() -> Config:
    return Config(REPO_ROOT / "alembic.ini")


def upgrade(engine: Engine) -> None:
    """Migrate the database to the newest revision."""
    _migrate(engine, command.upgrade, "head")


def downgrade(engine: Engine, revision: str) -> None:
    _migrate(engine, command.downgrade, revision)


def _migrate(engine: Engine, step: Callable[[Config, str], None], revision: str) -> None:
    with engine.begin() as connection:
        config = _alembic_config()
        config.attributes["connection"] = connection
        step(config, revision)


def head_revision() -> str | None:
    return ScriptDirectory.from_config(_alembic_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def empty_all_tables(engine: Engine) -> None:
    """Delete every row the tests wrote, keeping the schema and Alembic's bookkeeping.

    The snapshot log refuses TRUNCATE through a trigger (ADR-0002), so user triggers
    are off for the length of this transaction. Only a throwaway database gets this.
    """
    tables = [quote(engine, t) for t in sorted(table_names(engine) - {"alembic_version"})]
    if not tables:
        return
    with engine.begin() as connection:
        for table in tables:
            connection.execute(text(f"alter table {table} disable trigger user"))
        connection.execute(text(f"truncate {', '.join(tables)} restart identity cascade"))
        for table in tables:
            connection.execute(text(f"alter table {table} enable trigger user"))


def quote(engine: Engine, identifier: str) -> str:
    return engine.dialect.identifier_preparer.quote(identifier)


def rows(engine: Engine, sql: str, **parameters: object) -> list[tuple[Any, ...]]:
    """The rows a query gives, each as a tuple: what a test compares with its expectation."""
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql), parameters)]


def core_rows_as_json(engine: Engine) -> str:
    """Every row of every table but the snapshot log and the bookkeeping, as one JSON text:
    what a check for values that must never reach the core tables searches."""
    with engine.connect() as connection:
        tables = connection.execute(
            text(
                "select tablename from pg_tables where schemaname = 'public'"
                " and tablename not in ('snapshot', 'alembic_version', 'pipeline_run')"
                " order by tablename"
            )
        ).scalars()
        rows = {
            table: connection.execute(text(f"select row_to_json(t) from {table} t")).scalars().all()
            for table in tables
        }
    return json.dumps(rows, ensure_ascii=False, default=str)
