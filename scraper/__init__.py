"""The scraper: fetches raw responses from e-nabavki and the other public sources.

Everything fetched goes, unchanged, into the append-only snapshot log (ADR-0002); the
pipeline turns snapshots into core tables. Tests never hit live websites: they replay
recorded responses, with personal data masked.

`fetch_notices` is the entry point for Tenders. Run it, followed by the pipeline, with
`uv run python -m scraper notices FIRST LAST` (see README.md).
"""

from dataclasses import dataclass

from sqlalchemy import Engine

from scraper import snapshot_log
from scraper.portal import DateWindow, PortalClient


@dataclass(frozen=True)
class FetchReport:
    fetched: int  # Responses received.
    appended: int  # Of those, the ones new to the snapshot log.


def fetch_notices(engine: Engine, portal: PortalClient, window: DateWindow) -> FetchReport:
    """Fetch the notices published in the window into the snapshot log.

    Each response is committed as soon as it arrives, so a run the portal stops
    (`PortalStopped`) keeps everything it fetched before that.
    """
    fetched = appended = 0
    for response in portal.notices(window):
        with engine.begin() as connection:
            if snapshot_log.record(connection, response) is not None:
                appended += 1
        fetched += 1
    return FetchReport(fetched, appended)
