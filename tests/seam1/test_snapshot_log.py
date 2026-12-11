"""Seam 1, the snapshot log (ADR-0002): every raw response, append-only and hash-chained."""

import hashlib
import json
from datetime import UTC, datetime

import pytest
import time_machine
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import DBAPIError

import scraper
from scraper import snapshot_log
from scraper.__main__ import main as scraper_command
from scraper.portal import NOTICE_DETAIL_URL, SOURCE, RawResponse
from tests.support.portal import RECORDING, recorded_portal

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fetch_the_recorded_window(engine: Engine) -> None:
    with recorded_portal() as portal:
        scraper.fetch_notices(engine, portal, RECORDING.window)


def test_fetching_a_window_stores_every_response_exactly_as_it_arrived(database: Engine) -> None:
    with time_machine.travel(FETCHED_AT, tick=False):
        fetch_the_recorded_window(database)

    with database.connect() as connection:
        entries = connection.execute(
            text(
                "select source, url, request_body, fetched_at, content, content_hash"
                " from snapshot order by id"
            )
        ).all()
    assert [(e.url, e.request_body, bytes(e.content)) for e in entries] == [
        (x.url, x.request_body, x.content) for x in RECORDING.window_exchanges
    ]
    assert {(e.source, e.fetched_at) for e in entries} == {("e-nabavki", FETCHED_AT)}
    assert [e.content_hash for e in entries] == [sha256(bytes(e.content)) for e in entries]


def test_the_chain_check_passes_on_an_untouched_log(database: Engine) -> None:
    fetch_the_recorded_window(database)

    with database.connect() as connection:
        check = snapshot_log.verify(connection)
        last_hash = connection.execute(
            text("select entry_hash from snapshot order by id desc limit 1")
        ).scalar_one()

    assert check.intact
    assert check.entries == len(RECORDING.window_exchanges)
    assert check.head == last_hash


def test_the_chain_check_passes_on_an_empty_log(database: Engine) -> None:
    with database.connect() as connection:
        check = snapshot_log.verify(connection)

    assert (check.intact, check.entries, check.head) == (True, 0, None)


@pytest.mark.parametrize(
    ("tampering", "first_broken_entry"),
    [
        ("update snapshot set content = content || ' '::bytea where id = 3", 3),
        ("update snapshot set fetched_at = fetched_at - interval '1 day' where id = 2", 2),
        ("update snapshot set url = 'https://e-nabavki.gov.mk/elsewhere' where id = 4", 4),
        (
            "update snapshot set content = 'null'::bytea,"
            " content_hash = encode(sha256('null'::bytea), 'hex') where id = 2",
            2,
        ),
        ("delete from snapshot where id = 3", 4),
        ("delete from snapshot where id = 1", 2),
    ],
    ids=[
        "content",
        "fetched-time",
        "url",
        "content-and-its-hash",
        "entry-removed",
        "first-entry-removed",
    ],
)
def test_the_chain_check_names_the_first_entry_after_tampering(
    database: Engine, tampering: str, first_broken_entry: int
) -> None:
    fetch_the_recorded_window(database)

    tamper(database, tampering)

    with database.connect() as connection:
        check = snapshot_log.verify(connection)
    assert not check.intact
    assert check.broken is not None
    assert check.broken.entry_id == first_broken_entry


def test_the_chain_check_command_names_the_first_broken_link(
    database: Engine, throwaway_database_url: URL, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setenv("DATABASE_URL", throwaway_database_url.render_as_string(False))
    fetch_the_recorded_window(database)
    assert scraper_command(["check-chain"]) == 0
    assert "intact" in capsys.readouterr().out

    tamper(database, "update snapshot set content = '{}'::bytea where id = 2")

    assert scraper_command(["check-chain"]) == 1
    assert "entry 2" in capsys.readouterr().out


@pytest.mark.parametrize(
    "change",
    [
        "update snapshot set content = '{}'::bytea where id = 1",
        "delete from snapshot where id = 1",
        "truncate snapshot cascade",
    ],
    ids=["update", "delete", "truncate"],
)
def test_the_database_refuses_to_change_or_remove_a_snapshot(database: Engine, change: str) -> None:
    fetch_the_recorded_window(database)

    with pytest.raises(DBAPIError, match="append-only"), database.begin() as connection:
        connection.execute(text(change))

    with database.connect() as connection:
        assert snapshot_log.verify(connection).entries == len(RECORDING.window_exchanges)


def test_a_changed_response_is_a_new_entry_that_supersedes_the_earlier_one(
    database: Engine,
) -> None:
    first = response(b'{"Id":"x","Subject":"before"}', datetime(2026, 12, 1, tzinfo=UTC))
    changed = response(b'{"Id":"x","Subject":"after"}', datetime(2026, 12, 2, tzinfo=UTC))

    with database.begin() as connection:
        first_id = snapshot_log.record(connection, first)
        changed_id = snapshot_log.record(connection, changed)

    with database.connect() as connection:
        entries = connection.execute(
            text("select id, content, supersedes from snapshot order by id")
        ).all()
        assert snapshot_log.verify(connection).intact
    assert [(e.id, bytes(e.content), e.supersedes) for e in entries] == [
        (first_id, first.content, None),
        (changed_id, changed.content, first_id),
    ]


def test_an_unchanged_response_is_not_stored_again(database: Engine) -> None:
    fetch_the_recorded_window(database)

    fetch_the_recorded_window(database)

    with database.connect() as connection:
        count = connection.execute(text("select count(*) from snapshot")).scalar_one()
    assert count == len(RECORDING.window_exchanges)


def test_the_same_response_with_its_lists_in_another_order_is_not_stored_again(
    database: Engine,
) -> None:
    """The portal sends a notice's criteria in a different order from one request to the next."""
    fetch_the_recorded_window(database)
    recorded = RECORDING.notice("21619/2026")
    notice = recorded.json()
    notice["Procedure"]["Criterias"].reverse()
    refetched = RawResponse(
        SOURCE,
        recorded.url,
        recorded.request_body,
        datetime(2026, 12, 12, tzinfo=UTC),
        json.dumps(notice, ensure_ascii=False, separators=(",", ":")).encode(),
    )

    with database.begin() as connection:
        assert snapshot_log.record(connection, refetched) is None

    with database.connect() as connection:
        count = connection.execute(text("select count(*) from snapshot")).scalar_one()
    assert count == len(RECORDING.window_exchanges)


def response(content: bytes, fetched_at: datetime) -> RawResponse:
    return RawResponse(SOURCE, NOTICE_DETAIL_URL, '{"entityId":"x"}', fetched_at, content)


def tamper(engine: Engine, statement: str) -> None:
    """Change the log the way only someone who owns the database could: guard switched off."""
    with engine.begin() as connection:
        connection.execute(text("alter table snapshot disable trigger snapshot_append_only"))
        connection.execute(text(statement))
        connection.execute(text("alter table snapshot enable trigger snapshot_append_only"))
