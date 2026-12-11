"""The scraper: fetches raw responses from e-nabavki and the other public sources.

Everything fetched goes, unchanged, into the append-only snapshot log (ADR-0002); the
pipeline turns snapshots into core tables. Tests never hit live websites: they replay
recorded responses, with personal data masked.

`fetch_notices` fetches the Tenders published in a window, one request at a time:
`uv run python -m scraper notices FIRST LAST`. `scraper.backfill` fetches every record
kind for a date range, newest first, over several connections: `uv run python -m
scraper backfill FIRST LAST` (see README.md).
"""

from dataclasses import dataclass

from sqlalchemy import Engine

from scraper import snapshot_log
from scraper.kinds import NOTICE_DETAIL, NOTICES
from scraper.portal import DateWindow, PortalClient, RawResponse, Request

DEFAULT_PAGE_LENGTH = 100  # notices per list page for `fetch_notices`


@dataclass(frozen=True)
class FetchReport:
    fetched: int  # Responses received.
    appended: int  # Of those, the ones new to the snapshot log.


async def fetch_notices(
    engine: Engine,
    portal: PortalClient,
    window: DateWindow,
    *,
    page_length: int = DEFAULT_PAGE_LENGTH,
) -> FetchReport:
    """Fetch the notices published in the window into the snapshot log: every page of
    the notices list, then each notice's detail record.

    Each response is committed as soon as it arrives, so a run the portal stops
    (`PortalStopped`) keeps everything it fetched before that.
    """
    if page_length < 1:
        raise ValueError("A list page must hold at least one notice.")
    report = FetchReport(0, 0)
    details: dict[Request, None] = {}  # In list order, without repeats.
    start = 0
    while True:
        page = await portal.list_page(NOTICES.list_request(window, start, page_length))
        report = _store(engine, page.response, report)
        details.update(
            (request, None) for row in page.rows if (request := NOTICE_DETAIL.for_row(row))
        )
        start += page_length
        if not page.rows or start >= page.total:
            break
    for request in details:
        report = _store(engine, await portal.fetch(request), report)
    return report


def _store(engine: Engine, response: RawResponse, report: FetchReport) -> FetchReport:
    with engine.begin() as connection:
        appended = snapshot_log.record(connection, response) is not None
    return FetchReport(report.fetched + 1, report.appended + appended)
