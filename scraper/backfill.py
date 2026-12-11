"""The backfill: every record kind for a date range, newest first, into the snapshot log.

It fetches raw responses only. The pipeline turns them into core tables later, so a
long run can fill the log before any normaliser exists for a kind.

How it goes:
- **Newest first.** The current period from the range's last day backwards, a month
  at a time, then the archive years from 2022 down. Within each month it fetches
  every kind in turn, each list page before its detail records. So a run cut short
  still leaves whole recent months. The archive year is the portal session's state,
  not part of a request, so the snapshot log doesn't record it. It doesn't need to:
  a list request's period lies in the year it was asked under, and a detail record
  is only asked for under the year of the list it came from.
- **One list page per window where it can.** A month whose records don't fit on one
  page is cut in half, and the halves again, until each fits. Only a single day with
  more records than a page holds is paged through. Page lengths are the largest each
  list endpoint accepts (scraper/page_lengths.json, from `measure-page-lengths`).
- **Fewer requests.** Detail records already in the snapshot log are not fetched
  again, and kinds whose list rows carry what Argos needs have no detail requests at
  all (see `scraper.kinds`).
- **Resumable.** A window whose list pages and detail records are all in the log is
  recorded in `backfill_window`. A later run skips the windows that were complete
  after they had ended, and fetches no detail record twice. The snapshot log stores
  no response twice either, so a stopped or crashed run just starts again.
- **Parallel.** Requests run over the portal client's connections, under its shared
  rate ceiling, and the client's stop rules stop the whole run.
- **Bounded.** It stops at its deadline (the command's --max-hours) and, when the
  database has a size budget, once the database reaches it. Past the first budget
  line it keeps new response bodies in the local snapshot store (ADR-0005).

Wherever it stops, it says where, and everything fetched before then is kept.
"""

import asyncio
import itertools
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import Connection, Engine, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from db.schema import backfill_total, backfill_window, snapshot
from scraper import snapshot_log
from scraper.kinds import KINDS, RecordKind
from scraper.local_store import LocalStore
from scraper.portal import DateWindow, PortalClient, PortalStopped, RawResponse, Request

# The portal's archive holds 2008–2022 (ArchiveHandler.ashx?action=get, December 2026):
# everything earlier than this is reached by setting an archive year in the session.
CURRENT_PERIOD_STARTS = date(2023, 1, 1)
PAGE_LENGTHS_FILE = Path(__file__).with_name("page_lengths.json")
FALLBACK_PAGE_LENGTH = 100  # rows per list page, for an endpoint never measured
BATCH = 50  # responses written to the database together
BATCH_SECONDS = 10.0  # ... or after this long, whichever comes first
MB = 1024 * 1024
TIME_LIMIT_REACHED = "it reached its time limit"


@dataclass(frozen=True)
class Storage:
    """Where the backfill writes, and how big it may let the database grow.

    Once the database is `keep_locally_from` bytes or bigger, new response bodies go to
    the local store and the database keeps only their entries. Once it is `stop_at`
    bytes or bigger, the backfill stops. None means no such limit.
    """

    store: LocalStore = field(default_factory=LocalStore.from_env)
    keep_locally_from: int | None = None
    stop_at: int | None = None


@dataclass
class BackfillReport:
    fetched: int = 0  # Responses received
    appended: int = 0  # Of those, the ones new to the snapshot log
    kept_locally: int = 0  # Of those, the ones whose bodies went to the local store
    skipped: int = 0  # Detail records not fetched, because the log already had them
    windows: int = 0  # Windows completed by this run
    stopped: str | None = None  # Why it stopped before the end, or None when it finished
    where: str | None = None  # What it was doing when it stopped
    database_full: bool = False  # Whether it stopped because the database reached its limit


@dataclass(frozen=True)
class ProgressRow:
    kind: str
    year: int
    fetched: int  # Records in windows fetched completely
    total: int | None  # Records the portal lists for the year, when counted

    @property
    def remaining(self) -> int | None:
        return None if self.total is None else max(self.total - self.fetched, 0)


class _StorageFull(Exception):
    pass


class _TimeUp(Exception):
    pass


async def backfill(
    engine: Engine,
    portal: PortalClient,
    window: DateWindow,
    *,
    kinds: Iterable[RecordKind] = KINDS,
    page_lengths: Mapping[str, int] | None = None,
    storage: Storage | None = None,
    deadline: float | None = None,
    today: date | None = None,
) -> BackfillReport:
    """Fetch every record of the kinds in the window into the snapshot log, newest first.

    `deadline` is a time on the running event loop's clock (`loop.time()`) after which
    no new request starts. `today` is for tests: it decides which windows may still
    change and the day an undated list is filed under.
    """
    kinds = tuple(kinds)
    today = today or datetime.now(UTC).date()
    lengths = dict(load_page_lengths() if page_lengths is None else page_lengths)
    run = _Run(portal, _Log(engine, storage or Storage()), lengths, deadline, today)
    with engine.connect() as connection:
        run.load_progress(connection, kinds)
    try:
        for archive_year, period in _periods(window):
            await portal.use_archive_year(archive_year)
            jobs = run.count_jobs(kinds, period)
            if archive_year is None:
                jobs += [
                    run.list_job(kind, None, (-1, index))
                    for index, kind in enumerate(kinds)
                    if not kind.dated
                ]
            for month_index, month in enumerate(_months(period)):
                jobs += [
                    run.list_job(kind, month, (month_index, index))
                    for index, kind in enumerate(kinds)
                    if kind.dated
                ]
            await run.run(jobs)
            if run.report.stopped is not None:
                break
    except PortalStopped as stop:  # From switching the archive year
        run.stop(stop.reason, stop.url)
    finally:
        run.finish()
    return run.report


def progress(connection: Connection) -> list[ProgressRow]:
    """Per record kind and year: how many records are fetched, of how many the portal lists."""
    fetched: dict[tuple[str, int], int] = {}
    for row in connection.execute(
        select(backfill_window.c.kind, backfill_window.c.first_day, backfill_window.c.records)
    ):
        key = (row.kind, row.first_day.year)
        fetched[key] = fetched.get(key, 0) + row.records
    totals = {
        (row.kind, row.year): row.records
        for row in connection.execute(
            select(backfill_total.c.kind, backfill_total.c.year, backfill_total.c.records)
        )
    }
    order = {kind.name: index for index, kind in enumerate(KINDS)}
    return [
        ProgressRow(kind, year, fetched.get((kind, year), 0), totals.get((kind, year)))
        for kind, year in sorted(
            fetched.keys() | totals.keys(), key=lambda k: (order.get(k[0], len(order)), -k[1])
        )
    ]


def load_page_lengths(path: Path = PAGE_LENGTHS_FILE) -> dict[str, int]:
    """The largest page length each list endpoint accepted when last measured."""
    if not path.exists():
        return {}
    measured = json.loads(path.read_text(encoding="utf-8"))
    return {kind: int(entry["length"]) for kind, entry in measured.items()}


@dataclass(order=True)
class _Job:
    rank: tuple[object, ...]
    number: int
    describe: str = field(compare=False)
    work: Callable[[], Awaitable[None]] = field(compare=False)


@dataclass
class _Window:
    """A window being fetched: complete once its last detail record is in."""

    kind: RecordKind
    window: DateWindow
    records: int
    outstanding: int


class _Run:
    def __init__(
        self,
        portal: PortalClient,
        log: "_Log",
        page_lengths: dict[str, int],
        deadline: float | None,
        today: date,
    ) -> None:
        self.portal = portal
        self.log = log
        self.report = log.report
        self.page_lengths = page_lengths
        self.deadline = deadline
        self.today = today
        self.final: dict[str, set[date]] = {}  # Days whose windows need no fetching again
        self.counted: set[tuple[str, int]] = set()  # Kind-years counted for good
        self.failure: BaseException | None = None
        self._numbers = itertools.count()
        self._queue: asyncio.PriorityQueue[_Job] | None = None

    def load_progress(self, connection: Connection, kinds: tuple[RecordKind, ...]) -> None:
        names = [kind.name for kind in kinds]
        for row in connection.execute(
            select(backfill_window).where(backfill_window.c.kind.in_(names))
        ):
            if self._is_final(row.last_day, row.completed_at):
                days = self.final.setdefault(row.kind, set())
                days.update(_days(DateWindow(row.first_day, row.last_day)))
        for row in connection.execute(
            select(backfill_total).where(backfill_total.c.kind.in_(names))
        ):
            if self._is_final(date(row.year, 12, 31), row.counted_at):
                self.counted.add((row.kind, row.year))

    def _is_final(self, last_day: date, completed_at: datetime) -> bool:
        """Whether a window completed then is final, that is, can no longer change. Records
        keep being published under today's date, so a window is final once it was complete
        a whole day after it ended."""
        return completed_at.astimezone(UTC).date() >= last_day + timedelta(days=2)

    def stop(self, reason: str, where: str | None) -> None:
        if self.report.stopped is None:
            self.report.stopped, self.report.where = reason, where

    def stop_full(self, full: "_StorageFull", where: str | None) -> None:
        if self.report.stopped is None:
            self.report.database_full = True
        self.stop(str(full), where)

    def finish(self) -> None:
        """Write what is still waiting, then report a failure that was not a stop."""
        try:
            self.log.flush()
        except _StorageFull as full:
            self.stop_full(full, None)
        if self.failure is not None:
            raise self.failure

    async def run(self, jobs: list[_Job]) -> None:
        self._queue = asyncio.PriorityQueue()
        for job in jobs:
            self._queue.put_nowait(job)
        workers = [asyncio.create_task(self._work()) for _ in range(self.portal.connections)]
        try:
            await self._queue.join()
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    async def _work(self) -> None:
        assert self._queue is not None
        while True:
            job = await self._queue.get()
            try:
                if self.report.stopped is not None:
                    continue
                self._check_time()
                await job.work()
            except _TimeUp:
                self.stop(TIME_LIMIT_REACHED, job.describe)
            except PortalStopped as stop:
                self.stop(stop.reason, f"{job.describe} ({stop.url})")
            except _StorageFull as full:
                self.stop_full(full, job.describe)
            except Exception as error:  # Stop everything, keep what was fetched, re-raise.
                self.failure = self.failure or error
                self.stop(f"an unexpected error: {error!r}", job.describe)
            finally:
                self._queue.task_done()

    def _check_time(self) -> None:
        """Raise _TimeUp once the deadline has passed: no request starts after it."""
        if self.deadline is not None and asyncio.get_running_loop().time() >= self.deadline:
            raise _TimeUp

    def _enqueue(
        self, rank: tuple[object, ...], describe: str, work: Callable[[], Awaitable[None]]
    ) -> None:
        assert self._queue is not None
        self._queue.put_nowait(_Job(rank, next(self._numbers), describe, work))

    def _page_length(self, kind: RecordKind) -> int:
        return self.page_lengths.get(kind.name, FALLBACK_PAGE_LENGTH)

    def count_jobs(self, kinds: tuple[RecordKind, ...], period: DateWindow | None) -> list[_Job]:
        """Ask how many records each kind has in each year the period touches (one row
        each), so the progress report can say what remains."""
        if period is None:
            return []
        jobs = []
        for year in range(period.last.year, period.first.year - 1, -1):
            for index, kind in enumerate(kinds):
                if kind.dated and (kind.name, year) not in self.counted:
                    jobs.append(self._count_job(kind, year, (-2, -year, index)))
        return jobs

    def _count_job(self, kind: RecordKind, year: int, rank: tuple[object, ...]) -> _Job:
        whole_year = DateWindow(date(year, 1, 1), min(date(year, 12, 31), self.today))

        async def work() -> None:
            page = await self.portal.list_page(kind.list_request(whole_year, 0, 1))
            self.log.add(page.response)
            self.log.counted(kind.name, year, page.total)

        return _Job(rank, next(self._numbers), f"counting {kind.name} in {year}", work)

    def list_job(
        self, kind: RecordKind, window: DateWindow | None, rank: tuple[object, ...]
    ) -> _Job:
        describe = f"{kind.name} {window}" if window else f"{kind.name} (as listed on {self.today})"
        return _Job(
            (*rank, 1), next(self._numbers), describe, lambda: self._list(kind, window, rank)
        )

    async def _list(
        self, kind: RecordKind, window: DateWindow | None, rank: tuple[object, ...]
    ) -> None:
        if window is not None and _days(window) <= self.final.get(kind.name, set()):
            return  # Fetched completely, after it had ended: nothing new can be in it.
        length = self._page_length(kind)
        page = await self.portal.list_page(kind.list_request(window, 0, length))
        self.log.add(page.response)
        if window is not None and page.total > len(page.rows) and window.days > 1:
            for half_index, half in enumerate(window.halves()):
                half_rank = (*rank, half_index)
                self._enqueue(
                    (*half_rank, 1), f"{kind.name} {half}", self._lister(kind, half, half_rank)
                )
            return
        rows, total = list(page.rows), page.total
        while page.rows and len(rows) < total:  # One day with more records than a page holds
            self._check_time()
            page = await self.portal.list_page(kind.list_request(window, len(rows), length))
            self.log.add(page.response)
            rows += page.rows
        details: dict[tuple[str, str], Request] = {}
        if kind.detail is not None:
            for row in rows:
                request = kind.detail.for_row(row)
                if request is not None:
                    details.setdefault((request.url, request.body), request)
        wanted = self.log.not_in_log(list(details.values()))
        self.report.skipped += len(details) - len(wanted)
        listed = _Window(kind, window or DateWindow(self.today, self.today), total, len(wanted))
        if not wanted:
            self._complete(listed)
        for request in wanted:
            self._enqueue(
                (*rank, 0),
                f"{kind.name} {window or ''} detail {request.body}",
                self._detailer(request, listed),
            )

    def _lister(
        self, kind: RecordKind, window: DateWindow, rank: tuple[object, ...]
    ) -> Callable[[], Awaitable[None]]:
        return lambda: self._list(kind, window, rank)

    def _detailer(self, request: Request, listed: _Window) -> Callable[[], Awaitable[None]]:
        async def work() -> None:
            self.log.add(await self.portal.fetch(request))
            listed.outstanding -= 1
            if listed.outstanding == 0:
                self._complete(listed)

        return work

    def _complete(self, listed: _Window) -> None:
        self.log.window_done(listed)
        self.report.windows += 1


class _Log:
    """Writes responses to the snapshot log in batches, with each window's completion
    in the same transaction as its last response."""

    def __init__(self, engine: Engine, storage: Storage) -> None:
        self.engine = engine
        self.storage = storage
        self.report = BackfillReport()
        self._responses: list[RawResponse] = []
        self._windows: list[_Window] = []
        self._totals: list[tuple[str, int, int]] = []
        self._requested: set[tuple[str, str]] = set()
        self._last_flush: float | None = None

    def add(self, response: RawResponse) -> None:
        self._responses.append(response)
        self.report.fetched += 1
        now = asyncio.get_running_loop().time()
        if self._last_flush is None:
            self._last_flush = now
        if len(self._responses) >= BATCH or now - self._last_flush >= BATCH_SECONDS:
            self.flush()

    def window_done(self, window: _Window) -> None:
        self._windows.append(window)

    def counted(self, kind: str, year: int, records: int) -> None:
        self._totals.append((kind, year, records))

    def not_in_log(self, requests: list[Request]) -> list[Request]:
        """The requests neither made in this run nor already answered in the snapshot log."""
        fresh = [r for r in requests if (r.url, r.body) not in self._requested]
        in_log: set[tuple[str, str]] = set()
        if fresh:
            with self.engine.connect() as connection:
                in_log = {
                    (row.url, row.request_body)
                    for row in connection.execute(
                        select(snapshot.c.url, snapshot.c.request_body)
                        .where(
                            snapshot.c.request_body.in_({r.body for r in fresh}),
                            snapshot.c.url.in_({r.url for r in fresh}),
                        )
                        .distinct()
                    )
                }
        wanted = [r for r in fresh if (r.url, r.body) not in in_log]
        self._requested.update((r.url, r.body) for r in requests)
        return wanted

    def flush(self) -> None:
        """Write the waiting responses, completed windows and counts in one transaction."""
        self._last_flush = None
        if not (self._responses or self._windows or self._totals):
            return
        responses, windows, totals = self._responses, self._windows, self._totals
        self._responses, self._windows, self._totals = [], [], []
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            size = _database_size(connection) if self._has_budget else 0
            keep_locally = (
                self.storage.store
                if self.storage.keep_locally_from is not None
                and size >= self.storage.keep_locally_from
                else None
            )
            ids = snapshot_log.record_many(connection, responses, keep_locally=keep_locally)
            appended = sum(entry_id is not None for entry_id in ids)
            for done in windows:
                kind, window = done.kind.name, done.window
                overlapping = backfill_window.c.kind == kind
                if done.kind.dated:
                    # Windows are halves of halves of a month, so a stored one either holds
                    # this one, lies in it, or is apart from it: keep them apart.
                    overlapping &= (backfill_window.c.first_day <= window.last) & (
                        backfill_window.c.last_day >= window.first
                    )
                # else: an undated list, filed under the day it was fetched, replaces
                # the one fetched on any day before.
                connection.execute(delete(backfill_window).where(overlapping))
                connection.execute(
                    insert(backfill_window).values(
                        kind=kind,
                        first_day=window.first,
                        last_day=window.last,
                        records=done.records,
                        completed_at=now,
                    )
                )
            for kind, year, records in totals:
                statement = insert(backfill_total).values(
                    kind=kind, year=year, records=records, counted_at=now
                )
                connection.execute(
                    statement.on_conflict_do_update(
                        index_elements=[backfill_total.c.kind, backfill_total.c.year],
                        set_={"records": statement.excluded.records, "counted_at": now},
                    )
                )
        self.report.appended += appended
        if keep_locally is not None:
            self.report.kept_locally += appended
        if self.storage.stop_at is not None and size >= self.storage.stop_at:
            raise _StorageFull(
                f"the database reached {size / MB:.0f} MB, its limit of"
                f" {self.storage.stop_at / MB:.0f} MB"
            )

    @property
    def _has_budget(self) -> bool:
        return self.storage.keep_locally_from is not None or self.storage.stop_at is not None


def database_size(engine: Engine) -> int:
    with engine.connect() as connection:
        return _database_size(connection)


def _database_size(connection: Connection) -> int:
    return int(
        connection.execute(select(func.pg_database_size(func.current_database()))).scalar_one()
    )


def _periods(window: DateWindow) -> list[tuple[int | None, DateWindow | None]]:
    """The window's part in the current period, then its archive years, newest first.

    The current period always comes first, even when the window doesn't reach it,
    because the undated lists are fetched there."""
    current = None
    if window.last >= CURRENT_PERIOD_STARTS:
        current = DateWindow(max(window.first, CURRENT_PERIOD_STARTS), window.last)
    periods: list[tuple[int | None, DateWindow | None]] = [(None, current)]
    last_archive_year = min(window.last.year, CURRENT_PERIOD_STARTS.year - 1)
    for year in range(last_archive_year, window.first.year - 1, -1):
        periods.append(
            (
                year,
                DateWindow(
                    max(window.first, date(year, 1, 1)), min(window.last, date(year, 12, 31))
                ),
            )
        )
    return periods


def _months(period: DateWindow | None) -> list[DateWindow]:
    """The period cut into calendar months, the latest first."""
    if period is None:
        return []
    months = []
    last = period.last
    while last >= period.first:
        first = max(period.first, last.replace(day=1))
        months.append(DateWindow(first, last))
        last = first - timedelta(days=1)
    return months


def _days(window: DateWindow) -> set[date]:
    return {window.first + timedelta(days=n) for n in range(window.days)}
