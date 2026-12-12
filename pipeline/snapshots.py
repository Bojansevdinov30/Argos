"""The requests in the snapshot log, as the normalisers need them.

The snapshot log's reader (`scraper.snapshot_log.current`) gives each snapshot's content
alone. Some contents don't say what they answer, and the request does: the id a detail
record was asked for, or which of two lists at one URL a page belongs to.
"""

import json
from collections.abc import Iterable
from urllib.parse import parse_qsl

from sqlalchemy import Connection, select

from db.schema import snapshot
from pipeline.reading import json_object
from scraper.kinds import DIRECT_PURCHASES
from scraper.snapshot_log import Snapshot

# The search model's flag that asks the concluded-contracts grid for the Direct Purchases
# list rather than the Contracts list, which is at the same URL.
_QUARTERLY_FLAG = "ShowQuartalEvidenceContracts"


def request_bodies(connection: Connection, snapshots: Iterable[Snapshot]) -> dict[int, str]:
    """The request each of these snapshots answers, by the snapshot's id."""
    requests = connection.execute(
        select(snapshot.c.id, snapshot.c.request_body).where(
            snapshot.c.id.in_([entry.id for entry in snapshots])
        )
    )
    return {row.id: row.request_body for row in requests}


def search_model(request_body: str) -> dict[str, object]:
    """The search model a list request sends (its Discriminator); empty if it sends none."""
    fields = dict(parse_qsl(request_body, keep_blank_values=True))
    try:
        return json_object(json.loads(fields.get("Discriminator", "")))
    except ValueError:
        return {}


def asks_for_direct_purchases(request_body: str) -> bool:
    """Whether a request to the concluded-contracts grid asks for the Direct Purchases list."""
    wanted = DIRECT_PURCHASES.search_model(None)[_QUARTERLY_FLAG]
    return search_model(request_body).get(_QUARTERLY_FLAG) == wanted
