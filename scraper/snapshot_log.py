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

An entry's content may be kept in the local snapshot store instead of the database,
when the database is at its size budget (ADR-0005). Its content column is then null,
and readers find the content in the store by its hash, checked against that hash.
"""

import hashlib
import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, exists, func, insert, select
from sqlalchemy.dialects.postgresql import distinct_on

from db.schema import snapshot
from scraper.local_store import LocalStore
from scraper.portal import RawResponse

# The previous-entry hash of the first entry.
GENESIS = "0" * 64
# Postgres advisory lock that makes appends take turns, so the chain never forks.
_APPEND_LOCK = 0x4152474F53  # "ARGOS"
# Reads the log a few hundred entries at a time: it holds every response ever fetched.
_STREAMED = {"yield_per": 200}

_RequestKey = tuple[str, str, str]  # source, URL, request body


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
    # Entries whose content is kept in a local snapshot store that isn't here: their
    # links and entry hashes were checked, their content against its hash was not.
    missing: int = 0
    first_missing: int | None = None

    @property
    def intact(self) -> bool:
        return self.broken is None


class ContentUnavailable(Exception):
    """An entry's content is kept locally on another machine, or no longer matches its hash."""


@dataclass
class _Latest:
    """The latest entry for a request: what a new response to it is compared with."""

    id: int
    content_hash: str
    content: bytes | None  # Read only when the hashes differ
    kept_locally: bool


def record(
    connection: Connection, response: RawResponse, *, keep_locally: LocalStore | None = None
) -> int | None:
    """Append the response, unless it says the same as the latest response to the same request.

    Returns the new entry's id, or None when the log already had it. A different
    response to a request already in the log supersedes the latest entry for it. With
    `keep_locally`, the content goes to that local store and the entry keeps its hash.
    """
    return record_many(connection, [response], keep_locally=keep_locally)[0]


def record_many(
    connection: Connection,
    responses: Sequence[RawResponse],
    *,
    keep_locally: LocalStore | None = None,
) -> list[int | None]:
    """`record` for several responses at once, in order, in a few round trips.

    Returns each response's new entry id, or None where the log already had it.
    """
    if not responses:
        return []
    connection.execute(select(func.pg_advisory_xact_lock(_APPEND_LOCK)))
    latest = _latest_entries(connection, {_key(r) for r in responses})
    previous_hash = (
        connection.execute(
            select(snapshot.c.entry_hash).order_by(snapshot.c.id.desc()).limit(1)
        ).scalar_one_or_none()
        or GENESIS
    )
    reader = _Reader(keep_locally)
    ids: list[int | None] = []
    pending: list[tuple[int, dict[str, Any]]] = []  # Rows to insert, by place in `ids`
    response_content: dict[int, bytes] = {}  # The contents of those rows, by the same place

    def insert_pending() -> None:
        if not pending:
            return
        new_ids = list(
            connection.execute(
                insert(snapshot).returning(snapshot.c.id, sort_by_parameter_order=True),
                [row for _, row in pending],
            ).scalars()
        )
        if new_ids != sorted(new_ids):  # The chain's order must be the ids' order.
            raise RuntimeError("The database numbered a batch of snapshots out of order.")
        for (place, row), entry_id in zip(pending, new_ids, strict=True):
            ids[place] = entry_id
            latest[(row["source"], row["url"], row["request_body"])] = _Latest(
                entry_id, row["content_hash"], response_content[place], row["content"] is None
            )
        pending.clear()

    for response in responses:
        key = _key(response)
        if any((r["source"], r["url"], r["request_body"]) == key for _, r in pending):
            insert_pending()  # A second response to the same request in one batch
        content_hash = _sha256(response.content)
        earlier = latest.get(key)
        if earlier is not None and _says_the_same(
            connection, reader, earlier, response, content_hash
        ):
            ids.append(None)
            continue
        supersedes = earlier.id if earlier is not None else None
        if keep_locally is not None:
            keep_locally.put(content_hash, response.content)
        place = len(ids)
        ids.append(None)
        response_content[place] = response.content
        pending.append(
            (
                place,
                {
                    "source": response.source,
                    "url": response.url,
                    "request_body": response.request_body,
                    "fetched_at": response.fetched_at,
                    "content": None if keep_locally is not None else response.content,
                    "content_hash": content_hash,
                    "previous_hash": previous_hash,
                    "supersedes": supersedes,
                    "entry_hash": (
                        entry_hash := _entry_hash(
                            previous_hash,
                            response.source,
                            response.url,
                            response.request_body,
                            response.fetched_at,
                            content_hash,
                            supersedes,
                        )
                    ),
                },
            )
        )
        previous_hash = entry_hash
    insert_pending()
    return ids


def current(
    connection: Connection, source: str, url: str, *, local: LocalStore | None = None
) -> Iterator[Snapshot]:
    """The latest response to each request made to the URL, oldest first.

    "Latest" follows supersession: an entry that a later entry supersedes is left out.
    Contents kept locally are read from `local`, or else from the store
    ARGOS_LOCAL_SNAPSHOTS names; `ContentUnavailable` when it hasn't got one.
    """
    superseding = snapshot.alias("superseding")
    rows = connection.execute(
        select(snapshot.c.id, snapshot.c.content, snapshot.c.content_hash)
        .where(
            snapshot.c.source == source,
            snapshot.c.url == url,
            ~exists().where(superseding.c.supersedes == snapshot.c.id),
        )
        .order_by(snapshot.c.id),
        execution_options=_STREAMED,
    )
    reader = _Reader(local)
    for row in rows:
        if row.content is not None:
            yield Snapshot(id=row.id, content=bytes(row.content))
            continue
        content = reader.local(row.content_hash)
        if content is None or _sha256(content) != row.content_hash:
            raise ContentUnavailable(
                f"Snapshot {row.id}'s content is kept in the local snapshot store of the"
                f" machine that fetched it, and {reader.store} has no intact copy."
                f" Set ARGOS_LOCAL_SNAPSHOTS to that store (see README.md)."
            )
        yield Snapshot(id=row.id, content=content)


def verify(connection: Connection, *, local: LocalStore | None = None) -> ChainCheck:
    """Check every entry's hashes and its link to the entry before it, in order.

    Contents kept locally are checked too, from `local` or else from the store
    ARGOS_LOCAL_SNAPSHOTS names. A content that isn't there is counted as missing, not
    as a break: the entry's links and hash don't need it, and are still checked.
    """
    rows = connection.execute(select(snapshot).order_by(snapshot.c.id), execution_options=_STREAMED)
    reader = _Reader(local)
    checked, missing = 0, 0
    first_missing: int | None = None
    previous_id: int | None = None
    previous_hash = GENESIS
    for row in rows:
        checked += 1
        problem = None
        content = bytes(row.content) if row.content is not None else reader.local(row.content_hash)
        if content is None:
            missing += 1
            first_missing = first_missing or row.id
        if content is not None and _sha256(content) != row.content_hash:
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
            return ChainCheck(checked, None, BrokenLink(row.id, problem), missing, first_missing)
        previous_id, previous_hash = row.id, row.entry_hash
    return ChainCheck(checked, previous_hash if checked else None, None, missing, first_missing)


class _Reader:
    """Reads contents kept locally, opening the default store only when one is needed."""

    def __init__(self, store: LocalStore | None) -> None:
        self._store = store

    @property
    def store(self) -> LocalStore:
        if self._store is None:
            self._store = LocalStore.from_env()
        return self._store

    def local(self, content_hash: str) -> bytes | None:
        return self.store.get(content_hash)


def _key(response: RawResponse) -> _RequestKey:
    return (response.source, response.url, response.request_body)


def _latest_entries(connection: Connection, keys: set[_RequestKey]) -> dict[_RequestKey, _Latest]:
    """The latest entry for each of the requests, in one query."""
    rows = connection.execute(
        select(
            snapshot.c.id,
            snapshot.c.source,
            snapshot.c.url,
            snapshot.c.request_body,
            snapshot.c.content_hash,
            snapshot.c.content.is_(None).label("kept_locally"),
        )
        .where(
            snapshot.c.request_body.in_({body for _, _, body in keys}),
            snapshot.c.url.in_({url for _, url, _ in keys}),
        )
        .ext(distinct_on(snapshot.c.source, snapshot.c.url, snapshot.c.request_body))
        .order_by(snapshot.c.source, snapshot.c.url, snapshot.c.request_body, snapshot.c.id.desc())
    )
    return {
        (row.source, row.url, row.request_body): _Latest(
            row.id, row.content_hash, None, row.kept_locally
        )
        for row in rows
        if (row.source, row.url, row.request_body) in keys
    }


def _says_the_same(
    connection: Connection,
    reader: _Reader,
    earlier: _Latest,
    response: RawResponse,
    content_hash: str,
) -> bool:
    if earlier.content_hash == content_hash:
        return True
    if earlier.content is None:
        if earlier.kept_locally:
            earlier.content = reader.local(earlier.content_hash)
        else:
            earlier.content = bytes(
                connection.execute(
                    select(snapshot.c.content).where(snapshot.c.id == earlier.id)
                ).scalar_one()
            )
    # A content this machine doesn't have can't be compared: store the response again.
    return earlier.content is not None and _comparable(earlier.content) == _comparable(
        response.content
    )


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
