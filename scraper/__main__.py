"""The scraper's commands, run against DATABASE_URL.

uv run python -m scraper notices 2026-12-01 2026-12-07 [--max-rate 5]
    Fetch the notices published in the window (both days included) into the
    snapshot log, then run the pipeline, which normalises them.

uv run python -m scraper check-chain
    Verify every snapshot-log entry's hashes and its link to the entry before it,
    and name the first broken link if there is one.
"""

import argparse
import sys
from datetime import date

from sqlalchemy import Engine

import pipeline
import scraper
from db import database_url, open_engine
from scraper import snapshot_log
from scraper.portal import DEFAULT_MAX_RATE, DateWindow, PortalClient, PortalStopped

# Exit codes.
OK = 0
CHAIN_BROKEN = 1
PORTAL_STOPPED = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scraper", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    notices = commands.add_parser(
        "notices", help="fetch the notices published in a window, then run the pipeline"
    )
    notices.add_argument("first", type=date.fromisoformat, help="first day, e.g. 2026-12-01")
    notices.add_argument("last", type=date.fromisoformat, help="last day, included")
    notices.add_argument(
        "--max-rate",
        type=float,
        default=DEFAULT_MAX_RATE,
        help=f"rate ceiling in requests per second (default {DEFAULT_MAX_RATE:g})",
    )
    commands.add_parser("check-chain", help="verify the snapshot log's hash chain")
    args = parser.parse_args(argv)

    if args.command == "notices":
        try:
            window = DateWindow(args.first, args.last)
        except ValueError as error:
            parser.error(str(error))
        with open_engine(database_url()) as engine:
            return _notices(engine, window, args.max_rate)
    with open_engine(database_url()) as engine:
        return _check_chain(engine)


def _notices(engine: Engine, window: DateWindow, max_rate: float) -> int:
    with PortalClient(max_rate=max_rate) as portal:
        try:
            report = scraper.fetch_notices(engine, portal, window)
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
    return OK


if __name__ == "__main__":
    sys.exit(main())
