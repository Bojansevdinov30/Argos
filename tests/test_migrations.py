"""Seam 1, the schema: migrations build it on an empty Postgres and take it down again."""

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, text

from db.schema import metadata
from tests.support.databases import (
    current_revision,
    downgrade,
    head_revision,
    table_names,
    upgrade,
)


def test_migrations_take_an_empty_database_to_head_and_back(empty_database: Engine) -> None:
    upgrade(empty_database)
    assert current_revision(empty_database) == head_revision()

    downgrade(empty_database, "base")
    assert table_names(empty_database) == {"alembic_version"}

    upgrade(empty_database)
    assert current_revision(empty_database) == head_revision()


def test_migrations_build_exactly_the_tables_in_the_schema_module(database: Engine) -> None:
    with database.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, metadata) == []


def test_every_table_has_row_level_security_enabled(database: Engine) -> None:
    """Supabase exposes the `public` schema through its Data API. Row level security
    without policies closes that door, while Argos itself connects as the tables'
    owner and is unaffected."""
    with database.connect() as connection:
        unprotected = connection.execute(
            text(
                "select c.relname from pg_class c"
                " join pg_namespace n on n.oid = c.relnamespace"
                " where n.nspname = 'public' and c.relkind in ('r', 'p')"
                " and not c.relrowsecurity"
            )
        ).scalars()
        assert sorted(unprotected) == []
