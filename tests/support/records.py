"""Putting records in the snapshot log, as fetched responses, and changing them first.

Every kind's test support stores its recorded exchanges this way, under the very request
that fetched each one, so the pipeline reads them as it reads a backfill's.
"""

import copy
import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine

import pipeline
from scraper import snapshot_log
from scraper.portal import SOURCE, RawResponse
from tests.support.portal import Exchange


def record(
    engine: Engine, exchanges: Iterable[Exchange], fetched_at: datetime | None = None
) -> None:
    """Store the exchanges in the snapshot log, as fetched responses to their requests."""
    moment = fetched_at or datetime.now(UTC)
    with engine.begin() as connection:
        snapshot_log.record_many(
            connection,
            [RawResponse(SOURCE, e.url, e.request_body, moment, e.content) for e in exchanges],
        )


def load(engine: Engine, exchanges: Iterable[Exchange]) -> None:
    """Store the exchanges, then run the pipeline."""
    record(engine, exchanges)
    pipeline.run(engine)


def changed(exchange: Exchange, change: Callable[[dict[str, Any]], None]) -> Exchange:
    """The exchange with its record changed by `change`: a later response to its request."""
    body = copy.deepcopy(exchange.json())
    change(body)
    return Exchange(
        exchange.url, exchange.request_body, json.dumps(body, ensure_ascii=False).encode()
    )
