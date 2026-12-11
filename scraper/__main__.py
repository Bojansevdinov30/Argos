"""The scraper's commands, run against DATABASE_URL.

uv run python -m scraper backfill 2019-01-01 2026-12-11 [--max-hours 4]
    Fetch every record kind published in the range into the snapshot log, newest
    first, over several connections, for at most --max-hours. Run it again to resume.

uv run python -m scraper progress
    Per record kind and year: how many records are fetched and how many remain.

uv run python -m scraper measure-page-lengths [--first 2026-11-01 --last 2026-11-30] [--kinds ...]
    Measure the largest page each list endpoint accepts over a month (default: the last
    complete one), into scraper/page_lengths.json.

uv run python -m scraper notices 2026-12-01 2026-12-07 [--max-rate 5]
    Fetch the notices published in the window (both days included) into the
    snapshot log, then run the pipeline, which normalises them.

uv run python -m scraper check-chain
    Verify every snapshot-log entry's hashes and its link to the entry before it,
    and name the first broken link if there is one, or the contents kept in a local
    snapshot store it could not find.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy import URL, Engine, func, select

import pipeline
import scraper
from db import database_url, open_engine
from db.schema import snapshot
from scraper import backfill as backfilling
from scraper import page_lengths, snapshot_log
from scraper.backfill import MB, BackfillReport, ProgressRow, Storage
from scraper.kinds import KINDS, KINDS_BY_NAME, RecordKind
from scraper.local_store import LocalStore
from scraper.portal import (
    DEFAULT_CONNECTIONS,
    DEFAULT_MAX_RATE,
    DateWindow,
    PortalClient,
    PortalStopped,
)

# Exit codes.
OK = 0
CHAIN_BROKEN = 1
CONTENTS_MISSING = 2  # The chain is intact, but some contents kept locally aren't here
PORTAL_STOPPED = 3
DATABASE_FULL = 4

DEFAULT_MAX_HOURS = 4.0
# Supabase's free plan holds 500 MB and turns read-only past it. Keep new response
# bodies locally from 350 MB on, and stop at 450 MB, leaving room for the core tables.
SUPABASE_KEEP_LOCALLY_FROM_MB = 350
SUPABASE_STOP_AT_MB = 450

LoopFactory = Callable[[], asyncio.AbstractEventLoop]


def main(argv: list[str] | None = None, *, loop_factory: LoopFactory | None = None) -> int:
    """Run a command. `loop_factory` is for tests, which run the event loop on a virtual clock."""
    parser = argparse.ArgumentParser(prog="python -m scraper", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    backfill_parser = commands.add_parser(
        "backfill", help="fetch every record kind in a date range into the snapshot log"
    )
    _window_arguments(backfill_parser)
    _kinds_argument(backfill_parser)
    _politeness_arguments(backfill_parser, DEFAULT_CONNECTIONS)
    backfill_parser.add_argument(
        "--max-hours",
        type=float,
        default=DEFAULT_MAX_HOURS,
        help=f"stop starting requests after this long (default {DEFAULT_MAX_HOURS:g})",
    )
    backfill_parser.add_argument(
        "--page-length", type=int, help="rows per list page for every kind (default: measured)"
    )
    backfill_parser.add_argument(
        "--keep-locally-from-mb",
        type=int,
        help="keep new response bodies in the local snapshot store once the database is this"
        f" big (default {SUPABASE_KEEP_LOCALLY_FROM_MB} on Supabase, else never)",
    )
    backfill_parser.add_argument(
        "--stop-at-mb",
        type=int,
        help=f"stop once the database is this big (default {SUPABASE_STOP_AT_MB} on Supabase,"
        " else never)",
    )

    commands.add_parser("progress", help="what a backfill has fetched, and what remains")

    measure = commands.add_parser(
        "measure-page-lengths", help="measure the largest page each list endpoint accepts"
    )
    measure.add_argument(
        "--first", type=date.fromisoformat, help="first day measured over (default: see --last)"
    )
    measure.add_argument(
        "--last",
        type=date.fromisoformat,
        help="last day measured over (default: the last complete month, a backfill's longest"
        " window)",
    )
    _kinds_argument(measure)
    _politeness_arguments(measure, 1)

    notices = commands.add_parser(
        "notices", help="fetch the notices published in a window, then run the pipeline"
    )
    _window_arguments(notices)
    _politeness_arguments(notices, 1)
    notices.add_argument(
        "--page-length",
        type=int,
        default=scraper.DEFAULT_PAGE_LENGTH,
        help=f"notices per list page (default {scraper.DEFAULT_PAGE_LENGTH})",
    )

    commands.add_parser("check-chain", help="verify the snapshot log's hash chain")
    args = parser.parse_args(argv)

    if args.command == "measure-page-lengths":
        month = page_lengths.last_complete_month(datetime.now(UTC).date())
        try:
            window = DateWindow(args.first or month.first, args.last or month.last)
        except ValueError as error:
            parser.error(str(error))
        return asyncio.run(_measure(window, args.kinds, args.max_rate), loop_factory=loop_factory)
    url = database_url()
    if args.command in ("backfill", "notices"):
        try:
            window = DateWindow(args.first, args.last)
        except ValueError as error:
            parser.error(str(error))
        with open_engine(url) as engine:
            if args.command == "backfill":
                return asyncio.run(_backfill(engine, url, window, args), loop_factory=loop_factory)
            return asyncio.run(
                _notices(engine, window, args.max_rate, args.page_length),
                loop_factory=loop_factory,
            )
    with open_engine(url) as engine:
        if args.command == "progress":
            print(_progress_report(engine))
            return OK
        return _check_chain(engine)


def _window_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("first", type=date.fromisoformat, help="first day, e.g. 2026-12-01")
    parser.add_argument("last", type=date.fromisoformat, help="last day, included")


def _politeness_arguments(parser: argparse.ArgumentParser, connections: int) -> None:
    parser.add_argument(
        "--max-rate",
        type=float,
        default=DEFAULT_MAX_RATE,
        help=f"rate ceiling in requests per second (default {DEFAULT_MAX_RATE:g})",
    )
    if connections > 1:
        parser.add_argument(
            "--connections",
            type=int,
            default=connections,
            help=f"requests at a time, under the one ceiling (default {connections})",
        )


def _kinds_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--kinds",
        type=_kinds,
        default=KINDS,
        help=f"comma-separated record kinds (default all: {', '.join(KINDS_BY_NAME)})",
    )


def _kinds(text: str) -> tuple[RecordKind, ...]:
    names = [name.strip() for name in text.split(",") if name.strip()]
    unknown = [name for name in names if name not in KINDS_BY_NAME]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown record kind(s): {', '.join(unknown)}")
    return tuple(KINDS_BY_NAME[name] for name in names)


def _storage(url: URL, args: argparse.Namespace) -> Storage:
    """The size budget: the command's, or Supabase's free plan's when the database is there."""
    on_supabase = (url.host or "").endswith((".supabase.com", ".supabase.co"))
    keep_from = args.keep_locally_from_mb
    stop_at = args.stop_at_mb
    if on_supabase:
        keep_from = SUPABASE_KEEP_LOCALLY_FROM_MB if keep_from is None else keep_from
        stop_at = SUPABASE_STOP_AT_MB if stop_at is None else stop_at
    return Storage(
        LocalStore.from_env(),
        None if keep_from is None else keep_from * MB,
        None if stop_at is None else stop_at * MB,
    )


async def _backfill(engine: Engine, url: URL, window: DateWindow, args: argparse.Namespace) -> int:
    storage = _storage(url, args)
    lengths = None
    if args.page_length is not None:
        lengths = {kind.name: args.page_length for kind in KINDS}
    deadline = asyncio.get_running_loop().time() + args.max_hours * 3600
    async with PortalClient(max_rate=args.max_rate, connections=args.connections) as portal:
        report = await backfilling.backfill(
            engine,
            portal,
            window,
            kinds=args.kinds,
            page_lengths=lengths,
            storage=storage,
            deadline=deadline,
        )
    print(_backfill_summary(report, storage))
    print()
    print(_progress_report(engine))
    if report.stopped is None or report.stopped == backfilling.TIME_LIMIT_REACHED:
        return OK
    return DATABASE_FULL if report.database_full else PORTAL_STOPPED


def _backfill_summary(report: BackfillReport, storage: Storage) -> str:
    lines = [
        f"Fetched {report.fetched} responses, {report.appended} of them new to the snapshot log"
        f" ({report.kept_locally} kept in the local snapshot store, {storage.store}).",
        f"Completed {report.windows} windows; skipped {report.skipped} detail records already"
        " in the log.",
    ]
    if report.stopped is None:
        lines.append("Finished the range.")
    else:
        lines.append(f"Stopped because {report.stopped}, at {report.where}.")
        lines.append("What was fetched is kept. Run the same command again to resume.")
    return "\n".join(lines)


def _progress_report(engine: Engine) -> str:
    with engine.connect() as connection:
        rows = backfilling.progress(connection)
        entries, kept_locally = connection.execute(
            select(func.count(), func.count().filter(snapshot.c.content.is_(None)))
        ).one()
    size = backfilling.database_size(engine)
    lines = [_progress_table(rows)] if rows else ["No backfill has run yet."]
    lines.append(
        f"Snapshot log: {entries} entries, {kept_locally} of them with their body kept in a"
        f" local snapshot store. Database size: {size / MB:.0f} MB."
    )
    return "\n".join(lines)


def _progress_table(rows: list[ProgressRow]) -> str:
    header = f"{'kind':<22}{'year':>6}{'fetched':>10}{'total':>10}{'remaining':>11}"
    lines = [header, "-" * len(header)]
    for row in rows:
        total = "?" if row.total is None else f"{row.total:,}"
        remaining = "?" if row.remaining is None else f"{row.remaining:,}"
        lines.append(f"{row.kind:<22}{row.year:>6}{row.fetched:>10,}{total:>10}{remaining:>11}")
    return "\n".join(lines)


async def _measure(window: DateWindow, kinds: tuple[RecordKind, ...], max_rate: float) -> int:
    try:
        measurements = await page_lengths.measure_page_lengths(
            lambda: PortalClient(max_rate=max_rate, connections=1), kinds, window
        )
    except PortalStopped as stop:
        print(f"{stop} Nothing was written.", file=sys.stderr)
        return PORTAL_STOPPED
    page_lengths.write(measurements, backfilling.PAGE_LENGTHS_FILE)
    print(f"Measured over {window}:")
    for m in measurements:
        refused = f"; not {m.first_refused}, because {m.refused_because}" if m.first_refused else ""
        if m.length is None:
            print(f"{m.kind}: no length accepted{refused}. Its earlier measurement, if any, stays.")
        else:
            took = f"{m.seconds:g} s; {m.records:,} records"
            print(f"{m.kind}: {m.length} rows per page ({took}{refused})")
    print(f"Written to {backfilling.PAGE_LENGTHS_FILE}.")
    return OK


async def _notices(engine: Engine, window: DateWindow, max_rate: float, page_length: int) -> int:
    async with PortalClient(max_rate=max_rate, connections=1) as portal:
        try:
            report = await scraper.fetch_notices(engine, portal, window, page_length=page_length)
        except PortalStopped as stop:
            print(
                f"{stop} What was fetched before that is kept in the snapshot log."
                " The pipeline did not run.",
                file=sys.stderr,
            )
            return PORTAL_STOPPED
    print(f"Fetched {report.fetched} responses, {report.appended} of them new to the log.")
    print(f"Pipeline run {pipeline.run(engine)} finished.")
    return OK


def _check_chain(engine: Engine) -> int:
    with engine.connect() as connection:
        check = snapshot_log.verify(connection)
    if check.broken is not None:
        print(
            f"The snapshot log's chain is broken at entry {check.broken.entry_id}:"
            f" {check.broken.problem}."
        )
        return CHAIN_BROKEN
    head = f", ending in {check.head}" if check.head else ""
    print(f"The snapshot log's chain is intact: {check.entries} entries{head}.")
    if check.missing:
        print(
            f"But {check.missing} entries, from entry {check.first_missing} on, keep their"
            f" content in a local snapshot store, and {LocalStore.from_env()} hasn't got it,"
            " so it was not checked against its hash. Set ARGOS_LOCAL_SNAPSHOTS to the store"
            " that holds it (ADR-0005)."
        )
        return CONTENTS_MISSING
    return OK


if __name__ == "__main__":
    sys.exit(main())
