"""The snapshot log (ADR-0002): every raw response we ingest, append-only and hash-chained.

Each entry stores where a response came from (source, URL and request body), when it
was fetched, the response itself, its content hash, and the hash of the entry before
it. The entry's own hash covers all of these. So changing an entry, or removing or
reordering entries, breaks the chain at that point, and `verify` names where.

Entries are never updated or deleted: the database refuses both. When a request
already in the log gets a different response, the new response becomes a new entry
that supersedes the earlier one, which stays as it was. A response that says the same
as the latest one is not stored again. For JSON that means the same values, whatever
the order of keys and of list items: the portal sends a notice's criteria in a
different order from one request to the next.
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, exists, func, insert, select

from db.schema import snapshot
from scraper.portal import RawResponse

# The previous-entry hash of the first entry.
GENESIS = "0" * 64
# Postgres advisory lock that makes appends take turns, so the chain never forks.
_APPEND_LOCK = 0x4152474F53  # "ARGOS"
# Reads the log a few hundred entries at a time: it holds every response ever fetched.
_STREAMED = {"yield_per": 200}


@dataclass(frozen=True)
class Snapshot:
    """One entry of the log, as a reader of the raw responses needs it."""

    id: int
    content: bytes


@dataclass(frozen=True)
class BrokenLink:
    entry_id: int
    problem: str


@dataclass(frozen=True)
class ChainCheck:
    """The result of checking the whole chain: intact, or where it first breaks."""

    entries: int  # Checked: all of them when intact, else up to the broken one.
    head: str | None  # The last entry's hash, when the chain is intact and not empty.
    broken: BrokenLink | None

    @property
    def intact(self) -> bool:
        return self.broken is None


def record(connection: Connection, response: RawResponse) -> int | None:
    """Append the response, unless it says the same as the latest response to the same request.

    Returns the new entry's id, or None when the log already had it. A different
    response to a request already in the log supersedes the latest entry for it.
    """
    connection.execute(select(func.pg_advisory_xact_lock(_APPEND_LOCK)))
    latest = connection.execute(
        select(snapshot.c.id, snapshot.c.content_hash, snapshot.c.content)
        .where(
            snapshot.c.source == response.source,
            snapshot.c.url == response.url,
            snapshot.c.request_body == response.request_body,
        )
        .order_by(snapshot.c.id.desc())
        .limit(1)
    ).first()
    content_hash = _sha256(response.content)
    if latest is not None and (
        latest.content_hash == content_hash
        or _comparable(bytes(latest.content)) == _comparable(response.content)
    ):
        return None

    head = connection.execute(
        select(snapshot.c.entry_hash).order_by(snapshot.c.id.desc()).limit(1)
    ).scalar_one_or_none()
    previous_hash = head or GENESIS
    supersedes = latest.id if latest is not None else None
    entry_id: int = connection.execute(
        insert(snapshot)
        .values(
            source=response.source,
            url=response.url,
            request_body=response.request_body,
            fetched_at=response.fetched_at,
            content=response.content,
            content_hash=content_hash,
            previous_hash=previous_hash,
            supersedes=supersedes,
            entry_hash=_entry_hash(
                previous_hash,
                response.source,
                response.url,
                response.request_body,
                response.fetched_at,
                content_hash,
                supersedes,
            ),
        )
        .returning(snapshot.c.id)
    ).scalar_one()
    return entry_id


def current(connection: Connection, source: str, url: str) -> Iterator[Snapshot]:
    """The latest response to each request made to the URL, oldest first.

    "Latest" follows supersession: an entry that a later entry supersedes is left out.
    """
    superseding = snapshot.alias("superseding")
    rows = connection.execute(
        select(snapshot.c.id, snapshot.c.content)
        .where(
            snapshot.c.source == source,
            snapshot.c.url == url,
            ~exists().where(superseding.c.supersedes == snapshot.c.id),
        )
        .order_by(snapshot.c.id),
        execution_options=_STREAMED,
    )
    for row in rows:
        yield Snapshot(id=row.id, content=bytes(row.content))


def verify(connection: Connection) -> ChainCheck:
    """Check every entry's hashes and its link to the entry before it, in order."""
    rows = connection.execute(select(snapshot).order_by(snapshot.c.id), execution_options=_STREAMED)
    checked = 0
    previous_id: int | None = None
    previous_hash = GENESIS
    for row in rows:
        checked += 1
        problem = None
        if _sha256(bytes(row.content)) != row.content_hash:
            problem = "its content does not match its content hash"
        elif row.previous_hash != previous_hash:
            problem = (
                f"it does not link to entry {previous_id}, the entry before it"
                if previous_id is not None
                else "it is the first entry but does not start the chain"
            )
        elif row.entry_hash != _entry_hash(
            row.previous_hash,
            row.source,
            row.url,
            row.request_body,
            row.fetched_at,
            row.content_hash,
            row.supersedes,
        ):
            problem = "its hash does not match what it records"
        if problem is not None:
            return ChainCheck(checked, None, BrokenLink(row.id, problem))
        previous_id, previous_hash = row.id, row.entry_hash
    return ChainCheck(checked, previous_hash if checked else None, None)


def _entry_hash(
    previous_hash: str,
    source: str,
    url: str,
    request_body: str,
    fetched_at: datetime,
    content_hash: str,
    supersedes: int | None,
) -> str:
    """SHA-256 over a JSON array of the entry's fields: unambiguous, and easy to recompute."""
    fields = [
        previous_hash,
        source,
        url,
        request_body,
        fetched_at.astimezone(UTC).isoformat(timespec="microseconds"),
        content_hash,
        supersedes,
    ]
    return _sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode())


def _comparable(content: bytes) -> bytes:
    """The content as compared with an earlier response: JSON in a canonical form, with keys
    and list items in a fixed order; anything else byte for byte."""
    try:
        value = json.loads(content)
    except ValueError:
        return content
    return _canonical_json(_canonical(value)).encode()


def _canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in value.items()}
    if isinstance(value, list):
        return sorted((_canonical(item) for item in value), key=_canonical_json)
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
