"""Alembic's environment: runs the migrations online against Postgres.

The connection comes from a caller that passes one in `config.attributes["connection"]`
(the test harness does), or else from DATABASE_URL.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from db import database_url, open_engine
from db.schema import metadata

config = context.config

if config.config_file_name is not None and config.attributes.get("connection") is None:
    fileConfig(config.config_file_name)


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Argos runs its migrations online only; offline (--sql) mode is not set up.")

given: Connection | None = config.attributes.get("connection")
if given is not None:
    run_migrations(given)
else:
    with open_engine(database_url()) as engine, engine.connect() as connection:
        run_migrations(connection)
