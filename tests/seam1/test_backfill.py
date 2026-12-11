"""Seam 1, the backfill: every record kind for a date range, newest first, into the snapshot log.

The portal is a fake one holding a made-up dataset (tests/support/fake_portal.py), on a
virtual clock. The database is real.
"""

import asyncio
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import Engine, text

from scraper import snapshot_log
from scraper.backfill import TIME_LIMIT_REACHED, BackfillReport, Storage, backfill, progress
from scraper.kinds import CONTRACTS, DIRECT_PURCHASES, KINDS, RecordKind
from scraper.local_store import LocalStore
from scraper.portal import DateWindow
from tests.support.fake_portal import DatasetPortal, Record, Seen, records
from tests.support.portal import portal_client
from tests.support.virtual_time import run_virtual

TODAY = date(2026, 12, 11)
NOVEMBER = [date(2026, 11, 3), date(2026, 11, 20)]
DECEMBER = [date(2026, 12, 2), date(2026, 12, 9)]
RANGE = DateWindow(date(2026, 11, 1), TODAY)


def dataset(days: list[date] = NOVEMBER + DECEMBER, per_day: int = 2) -> list[Record]:
    """Every kind on every day. Among the Direct Purchases, one a day is a framework
    agreement reported as evidence, which has a Contract detail record, as on the portal."""
    rows: list[Record] = []
    for kind in KINDS:
        if kind is CONTRACTS:
            rows += records(kind, days, per_day, ContractType=3, EvidenceItemType=0)
        elif kind is DIRECT_PURCHASES:
            rows += records(kind, days, per_day, ContractType=2, EvidenceItemType=6)
            rows += [
                Record(r.kind, f"{r.id}-framework", r.day, r.extra)
                for r in records(kind, days, 1, ContractType=2, EvidenceItemType=4)
            ]
        elif kind.dated:
            rows += records(kind, days, per_day)
        else:
            rows += records(kind, [date(2025, 5, 5)], 3)
    return rows


def run_backfill(
    engine: Engine,
    portal: DatasetPortal,
    window: DateWindow = RANGE,
    today: date = TODAY,
    **options: Any,
) -> BackfillReport:
    async def run() -> BackfillReport:
        async with portal_client(portal, connections=4) as client:
            return await backfill(engine, client, window, today=today, **options)

    return run_virtual(run())


def stored(engine: Engine) -> list[tuple[str, str, bytes]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text("select url, request_body, content from snapshot order by id")
        ).all()
    return [(r.url, r.request_body, bytes(r.content)) for r in rows]


def listed_ids(engine: Engine, kind: RecordKind) -> set[str]:
    """The ids of the kind's records on every list page in the snapshot log."""
    ids: set[str] = set()
    for url, body, content in stored(engine):
        if url == kind.list_url and kind.search_model(None).get(
            "ShowQuartalEvidenceContracts"
        ) == json.loads(_discriminator(body)).get("ShowQuartalEvidenceContracts"):
            ids |= {row["Id"] for row in json.loads(content)["data"]}
    return ids


def _discriminator(body: str) -> str:
    from urllib.parse import parse_qs

    return parse_qs(body)["Discriminator"][0]


def test_a_backfill_fetches_every_record_kind_in_the_range_into_the_snapshot_log(
    database: Engine,
) -> None:
    data = dataset()
    portal = DatasetPortal(data)

    report = run_backfill(database, portal)

    assert report.stopped is None
    for kind in KINDS:
        expected = {r.id for r in data if r.kind == kind.name}
        assert listed_ids(database, kind) == expected, kind.name
    assert sorted(portal.details) == sorted(clean_details(data))  # Each once, none missing
    entries = stored(database)
    assert len(entries) == len(portal.lists) + len(portal.details)
    assert report.fetched == len(entries) == report.appended


def month_of(seen_first: date) -> tuple[int, int]:
    return (seen_first.year, seen_first.month)


def test_it_lists_the_newest_month_first_then_the_archive_years_from_2022_down(
    database: Engine,
) -> None:
    days = [
        date(2021, 6, 1),
        date(2021, 12, 30),
        date(2022, 3, 3),
        date(2023, 1, 9),
        date(2023, 2, 1),
    ]
    data = dataset(days, per_day=1)
    portal = DatasetPortal(data)

    report = run_backfill(database, portal, DateWindow(date(2021, 6, 1), date(2023, 2, 28)))

    assert report.stopped is None
    windows = [s for s in portal.lists if s.first is not None and s.length > 1]
    months = [month_of(s.first) for s in windows if s.first is not None]
    assert months == sorted(months, reverse=True)
    assert months[0] == (2023, 2) and months[-1] == (2021, 6)
    sets = [s.what for s in portal.seen if s.what == "archive set"]
    assert len(sets) == 2  # 2022, then 2021: the current period needed no switch
    # Each record is visible only in its own year's session, so all of them being
    # listed means each year was fetched in the right session.
    for kind in KINDS:
        assert listed_ids(database, kind) == {r.id for r in data if r.kind == kind.name}


def test_a_window_too_big_for_one_page_is_cut_in_half_until_each_half_fits(
    database: Engine,
) -> None:
    days = [date(2026, 11, d) for d in (2, 9, 16, 23, 30)]
    data = dataset(days, per_day=2) + records(CONTRACTS, [date(2026, 11, 16)], 9, ContractType=3)
    portal = DatasetPortal(data)
    lengths = {kind.name: 3 for kind in KINDS}

    report = run_backfill(
        database, portal, DateWindow(date(2026, 11, 1), date(2026, 11, 30)), page_lengths=lengths
    )

    assert report.stopped is None
    for kind in KINDS:
        assert listed_ids(database, kind) == {r.id for r in data if r.kind == kind.name}
    notices = [s for s in portal.lists if s.kind == "notices" and s.length > 1]
    assert all(s.first is not None and s.last is not None for s in notices)
    # The month, its halves, and so on down to windows of at most one page each.
    assert (notices[0].first, notices[0].last) == (date(2026, 11, 1), date(2026, 11, 30))
    busy_day = [
        s for s in portal.lists if s.kind == "contracts" and s.first == s.last == date(2026, 11, 16)
    ]
    assert [s.what.rsplit("start=", 1)[1] for s in busy_day] == ["0", "3", "6", "9"]


def refuse_once(what: str) -> Callable[[Seen], httpx2.Response | None]:
    """A portal that answers 429 to the request for `what`, once."""
    refused: list[str] = []

    def refuse(seen: Seen) -> httpx2.Response | None:
        if seen.what == what and not refused:
            refused.append(what)
            return httpx2.Response(429)
        return None

    return refuse


def test_a_refusal_stops_the_run_which_says_where_and_keeps_what_it_fetched(
    database: Engine,
) -> None:
    data = dataset()
    december_notice = next(r for r in data if r.kind == "notices" and r.day == DECEMBER[0])
    portal = DatasetPortal(data, refuse=refuse_once(f"detail {december_notice.id}"))

    report = run_backfill(database, portal)

    assert report.stopped is not None and "429" in report.stopped
    assert report.where is not None and december_notice.id in report.where
    assert len(stored(database)) == report.appended > 0
    assert len(portal.seen) < 40  # It stopped soon, rather than finish the range


def test_a_stopped_run_resumes_where_it_stopped_without_duplicate_snapshots(
    database: Engine,
) -> None:
    data = dataset()
    november_annex = next(r for r in data if r.kind == "annexes" and r.day == NOVEMBER[1])
    first = DatasetPortal(data, refuse=refuse_once(f"detail {november_annex.id}"))
    assert run_backfill(database, first).stopped is not None
    fetched_first = set(first.details) - {november_annex.id}

    second = DatasetPortal(data)
    report = run_backfill(database, second)

    assert report.stopped is None
    assert not fetched_first & set(second.details)  # No detail record fetched twice
    entries = stored(database)
    assert len(entries) == len({(url, body) for url, body, _ in entries})  # No duplicates
    assert sorted(fetched_first | set(second.details)) == sorted(clean_details(data))


def clean_details(data: list[Record]) -> list[str]:
    """The detail records the data has: every notice, Contract, Annex and realized
    Contract, and the Direct Purchases that are framework agreements."""
    fields = {"notices": "Id", "contracts": "EntityId", "annexes": "Id", "realized-contracts": "Id"}
    return [
        r.row()["EntityId"] if r.kind == "direct-purchases" else r.row()[fields[r.kind]]
        for r in data
        if r.kind in fields or r.id.endswith("-framework")
    ]


def test_a_finished_month_is_not_fetched_again_but_the_current_one_is(database: Engine) -> None:
    data = dataset()
    run_backfill(database, DatasetPortal(data))

    again = DatasetPortal(data)
    report = run_backfill(database, again)

    assert report.stopped is None
    months = {month_of(s.first) for s in again.lists if s.first is not None and s.length > 1}
    assert months == {(2026, 12)}  # November ended before the first run: it is final
    assert again.details == []  # Every detail record was in the log already
    assert report.appended == 0


def test_the_progress_report_says_per_kind_and_year_what_is_fetched_and_what_remains(
    database: Engine,
) -> None:
    data = dataset()
    december_notice = next(r for r in data if r.kind == "notices" and r.day == DECEMBER[1])
    run_backfill(database, DatasetPortal(data, refuse=refuse_once(f"detail {december_notice.id}")))

    with database.connect() as connection:
        stopped = {(row.kind, row.year): row for row in progress(connection)}
    run_backfill(database, DatasetPortal(data))
    with database.connect() as connection:
        finished = {(row.kind, row.year): row for row in progress(connection)}

    notices = stopped[("notices", 2026)]
    assert (notices.total, notices.remaining) == (8, 8)  # December's notices were cut short
    for kind in KINDS:
        if kind.dated:
            row = finished[(kind.name, 2026)]
            total = len([r for r in data if r.kind == kind.name])
            assert (row.fetched, row.total, row.remaining) == (total, total, 0), kind.name
    assert finished[("negative-references", 2026)].fetched == 3


def test_a_list_without_dates_counts_once_however_many_days_it_is_fetched_on(
    database: Engine,
) -> None:
    data = dataset()

    run_backfill(database, DatasetPortal(data))
    run_backfill(database, DatasetPortal(data), today=TODAY + timedelta(days=1))

    with database.connect() as connection:
        rows = {(row.kind, row.year): row for row in progress(connection)}
    assert rows[("negative-references", 2026)].fetched == 3


def test_a_run_stops_at_its_time_limit_and_the_next_run_carries_on(database: Engine) -> None:
    data = dataset()

    async def run_for(seconds: float) -> BackfillReport:
        async with portal_client(DatasetPortal(data), connections=4) as client:
            deadline = asyncio.get_running_loop().time() + seconds
            return await backfill(database, client, RANGE, today=TODAY, deadline=deadline)

    cut_short = run_virtual(run_for(20.0))
    rest = run_virtual(run_for(3600.0))

    assert cut_short.stopped == TIME_LIMIT_REACHED
    assert 0 < cut_short.appended < len(clean_details(data))
    assert rest.stopped is None
    for kind in KINDS:
        assert listed_ids(database, kind) == {r.id for r in data if r.kind == kind.name}


def test_paging_through_a_busy_day_stops_at_the_time_limit_too(database: Engine) -> None:
    busy_day = date(2026, 11, 16)
    portal = DatasetPortal(records(CONTRACTS, [busy_day], 11, ContractType=3))

    async def second_page_slow(request: httpx2.Request) -> httpx2.Response:
        portal.latency = 5000.0 if b"start=3&" in request.content else 0.05
        return await portal(request)

    async def run() -> BackfillReport:
        async with portal_client(second_page_slow, connections=4) as client:
            deadline = asyncio.get_running_loop().time() + 3000.0
            return await backfill(
                database,
                client,
                DateWindow(busy_day, busy_day),
                kinds=(CONTRACTS,),
                page_lengths={"contracts": 3},
                today=TODAY,
                deadline=deadline,
            )

    report = run_virtual(run())

    assert report.stopped == TIME_LIMIT_REACHED
    pages = [s for s in portal.lists if s.first == s.last == busy_day]
    assert [s.what.rsplit("start=", 1)[1] for s in pages] == ["0", "3"]


def test_past_the_size_budget_new_bodies_are_kept_in_the_local_store(
    database: Engine, tmp_path: Path
) -> None:
    store = LocalStore(tmp_path / "snapshots")
    data = dataset()

    report = run_backfill(
        database, DatasetPortal(data), storage=Storage(store, keep_locally_from=0)
    )

    assert report.stopped is None
    assert report.kept_locally == report.appended > 0
    with database.connect() as connection:
        in_database = connection.execute(
            text("select count(*) from snapshot where content is not null")
        ).scalar_one()
        check = snapshot_log.verify(connection, local=store)
    assert in_database == 0
    assert check.intact and check.entries == report.appended


def test_under_the_size_budget_nothing_is_kept_locally(database: Engine, tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "snapshots")

    report = run_backfill(
        database, DatasetPortal(dataset()), storage=Storage(store, keep_locally_from=10**12)
    )

    assert report.kept_locally == 0
    assert not (tmp_path / "snapshots").exists()  # Only made when it is needed


def test_the_run_stops_when_the_database_reaches_its_limit(
    database: Engine, tmp_path: Path
) -> None:
    store = LocalStore(tmp_path / "snapshots")

    report = run_backfill(
        database, DatasetPortal(dataset()), storage=Storage(store, keep_locally_from=0, stop_at=0)
    )

    assert report.database_full
    assert report.stopped is not None and "limit" in report.stopped
    assert 0 < len(stored_entries(database)) == report.appended


def stored_entries(engine: Engine) -> list[int]:
    with engine.connect() as connection:
        return list(connection.execute(text("select id from snapshot")).scalars())
