"""The database connection an API route asks for."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Connection, Engine


def _connection(request: Request) -> Iterator[Connection]:
    engine: Engine = request.app.state.engine
    with engine.connect() as connection:
        yield connection


# A route parameter of this type gets a pooled connection, released when the request is done.
DatabaseConnection = Annotated[Connection, Depends(_connection)]
