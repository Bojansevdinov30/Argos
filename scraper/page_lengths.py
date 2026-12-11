"""Measuring the largest page each list endpoint accepts, so the backfill asks for fewer pages.

For each record kind it asks for the first page of a window at growing lengths, and
keeps the largest length the portal honoured in full (every row asked for, or every
row there is) within `ACCEPTABLE_SECONDS`. The first length the portal cut short,
failed on or was too slow with ends that kind's ladder, and the measurement says
why. The window should be a busy month: the backfill never lists more than a month
at once, and the portal is much slower over longer windows (a page of 100 realized
Contracts took 24 s over 2023–2026, but 2 s over one month, in December 2026). A
refusal (challenge, 403 or 429) ends the whole measurement, as it ends any run.

The answers are probes, not data: they are not stored in the snapshot log. The
measurements go to scraper/page_lengths.json, which the backfill reads.
"""

import asyncio
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from scraper.kinds import RecordKind
from scraper.portal import SLOW, DateWindow, PortalClient, PortalStopped

LADDER = (100, 250, 500, 1000, 2000, 5000, 10000)
# A page slower than this would make the client halve its rate on every such page.
ACCEPTABLE_SECONDS = SLOW


@dataclass(frozen=True)
class Measurement:
    kind: str
    length: int | None  # The largest length the portal honoured in full, if any
    seconds: float  # How long that page took
    records: int  # Records in the window measured over
    first_refused: int | None  # The first length it did not honour, or None
    refused_because: str | None  # What went wrong with that length
    measured_on: str  # ISO date


def last_complete_month(today: date) -> DateWindow:
    """The calendar month before today's: a whole month, with every record in it published."""
    last = today.replace(day=1) - timedelta(days=1)
    return DateWindow(last.replace(day=1), last)


async def measure_page_lengths(
    new_client: Callable[[], PortalClient],
    kinds: Iterable[RecordKind],
    window: DateWindow,
    *,
    ladder: tuple[int, ...] = LADDER,
) -> list[Measurement]:
    """Measure each kind over the window (undated kinds over their whole list).

    Each kind gets a client of its own, so errors on one endpoint's big pages, which
    stop that client, leave the others to be measured."""
    measurements = []
    for kind in kinds:
        async with new_client() as client:
            measurements.append(await _measure(client, kind, window, ladder))
    return measurements


async def _measure(
    client: PortalClient, kind: RecordKind, window: DateWindow, ladder: tuple[int, ...]
) -> Measurement:
    loop = asyncio.get_running_loop()
    best: int | None = None
    best_seconds, records = 0.0, 0
    refused: int | None = None
    because: str | None = None
    for length in ladder:
        started = loop.time()
        try:
            page = await client.list_page(
                kind.list_request(window if kind.dated else None, 0, length)
            )
        except PortalStopped as stop:
            if stop.refused:
                raise
            refused, because = length, stop.reason
            break
        seconds = loop.time() - started
        records = page.total
        if len(page.rows) < min(length, page.total):
            refused, because = length, f"it returned {len(page.rows)} of {length} rows"
            break
        if seconds > ACCEPTABLE_SECONDS:
            refused = length
            because = f"it took {seconds:.0f} s, more than {ACCEPTABLE_SECONDS:.0f}"
            break
        best, best_seconds = length, seconds
    return Measurement(
        kind.name,
        best,
        round(best_seconds, 1),
        records,
        refused,
        because,
        date.today().isoformat(),
    )


def write(measurements: list[Measurement], path: Path) -> None:
    """Merge the measurements into the file, one entry per kind. A kind that accepted no
    length this time keeps its earlier entry, if it has one."""
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for measurement in measurements:
        if measurement.length is None:
            continue
        entry = asdict(measurement)
        del entry["kind"]
        existing[measurement.kind] = entry
    path.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
