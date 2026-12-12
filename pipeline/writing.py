"""Writing the core tables so that writing the same rows again changes nothing.

A row is updated only where a value differs, so running the normaliser again on the same
snapshots leaves every row as it was.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, Connection, Table, and_, delete, tuple_
from sqlalchemy.dialects.postgresql import insert

Row = dict[str, Any]


def upsert(connection: Connection, table: Table, rows: Sequence[Row], keys: Sequence[str]) -> None:
    """Insert the rows, or update the existing ones only where something differs.

    Of several rows with the same keys, the last one wins.
    """
    unique = list({tuple(row[key] for key in keys): row for row in rows}.values())
    changing = [column for column in unique[0] if column not in keys] if unique else []
    if not changing:
        insert_new(connection, table, unique, keys)
        return
    statement = insert(table)
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=keys,
            set_={column: statement.excluded[column] for column in changing},
            where=tuple_(*(table.c[column] for column in changing)).is_distinct_from(
                tuple_(*(statement.excluded[column] for column in changing))
            ),
        ),
        unique,
    )


def insert_new(
    connection: Connection, table: Table, rows: Sequence[Row], keys: Sequence[str]
) -> None:
    """Insert the rows whose keys the table doesn't have yet, and leave the others alone."""
    unique = list({tuple(row[key] for key in keys): row for row in rows}.values())
    if unique:
        connection.execute(insert(table).on_conflict_do_nothing(index_elements=keys), unique)


def replace(
    connection: Connection,
    table: Table,
    rows: Sequence[Row],
    keys: Sequence[str],
    *,
    within: ColumnElement[bool],
) -> None:
    """Make the rows that `within` selects exactly these: remove the others, upsert these."""
    wanted = [tuple(row[key] for key in keys) for row in rows]
    unwanted = within
    if wanted:
        unwanted = and_(within, tuple_(*(table.c[key] for key in keys)).not_in(wanted))
    connection.execute(delete(table).where(unwanted))
    upsert(connection, table, rows, keys)
