"""The shared schema, as SQLAlchemy Core tables.

Alembic migrations in db/migrations create these tables: keep the two in step, and
check with `uv run alembic check`. Every table is in the `public` schema, which
Supabase exposes through its Data API, so every migration that creates a table also
enables row level security on it (tests/test_migrations.py checks this).
"""

from sqlalchemy import BigInteger, Column, DateTime, Identity, MetaData, Table

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

pipeline_run = Table(
    "pipeline_run",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    comment="One run of the pipeline. Results will name the run that produced them.",
)
