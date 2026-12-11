"""Measuring the largest page each list endpoint accepts, on a fake portal and a virtual clock."""

import re
from datetime import date
from pathlib import Path

import httpx2
import pytest

from scraper.backfill import load_page_lengths
from scraper.kinds import ANNEXES, NEGATIVE_REFERENCES, NOTICES, RecordKind
from scraper.page_lengths import Measurement, measure_page_lengths, write
from scraper.portal import DateWindow, PortalStopped
from tests.support.fake_portal import DatasetPortal, Seen, records
from tests.support.portal import portal_client
from tests.support.virtual_time import run_virtual

WINDOW = DateWindow(date(2026, 1, 1), date(2026, 12, 11))
LADDER = (100, 250, 500, 1000)
MANY = [date(2026, m, d) for m in range(1, 12) for d in range(1, 29)]  # 308 days
# 12 s of answer, and up to a second of the client waiting its turn under the rate ceiling:
# slower than the client's own limit, past which it halves its rate
SLOW = r"it took 1[23] s, more than 10"


def measure(portal: DatasetPortal, *kinds: RecordKind) -> list[Measurement]:
    return run_virtual(
        measure_page_lengths(
            lambda: portal_client(portal),
            kinds or (NOTICES,),
            WINDOW,
            ladder=LADDER,
        )
    )


def test_the_largest_length_the_portal_honours_in_full_is_the_one_measured() -> None:
    portal = DatasetPortal(records(NOTICES, MANY, 2), max_length=600)

    [measurement] = measure(portal)

    assert (measurement.kind, measurement.length, measurement.first_refused) == (
        "notices",
        500,
        1000,
    )
    assert measurement.refused_because == "it returned 600 of 1000 rows"
    assert measurement.records == 616


def test_a_list_shorter_than_the_ladder_is_measured_as_long_as_its_records() -> None:
    portal = DatasetPortal(records(NEGATIVE_REFERENCES, [date(2025, 5, 5)], 26))

    [measurement] = measure(portal, NEGATIVE_REFERENCES)

    assert (measurement.length, measurement.first_refused, measurement.records) == (1000, None, 26)


def test_a_page_that_takes_too_long_counts_as_refused() -> None:
    portal = DatasetPortal(records(NOTICES, MANY, 2) + records(ANNEXES, MANY, 2))
    slow = DatasetPortal(portal.dataset)

    async def slow_for_big_pages(request: httpx2.Request) -> httpx2.Response:
        if b"length=1000" in request.content:
            slow.latency = 12.0
        response = await slow(request)
        slow.latency = 0.05
        return response

    [notices, annexes] = run_virtual(
        measure_page_lengths(
            lambda: portal_client(slow_for_big_pages), (NOTICES, ANNEXES), WINDOW, ladder=LADDER
        )
    )

    assert (notices.length, notices.first_refused) == (500, 1000)
    assert re.fullmatch(SLOW, notices.refused_because or "")
    assert (annexes.length, annexes.first_refused) == (500, 1000)


def test_an_endpoint_that_accepts_no_length_is_reported_and_the_others_are_still_measured() -> None:
    portal = DatasetPortal(records(NOTICES, MANY, 2) + records(ANNEXES, MANY, 2))

    async def notices_always_slow(request: httpx2.Request) -> httpx2.Response:
        portal.latency = 12.0 if b"Notices" in request.url.path.encode() else 0.05
        return await portal(request)

    [notices, annexes] = run_virtual(
        measure_page_lengths(
            lambda: portal_client(notices_always_slow), (NOTICES, ANNEXES), WINDOW, ladder=LADDER
        )
    )

    assert (notices.length, notices.first_refused) == (None, 100)
    assert re.fullmatch(SLOW, notices.refused_because or "")
    assert (annexes.length, annexes.first_refused) == (1000, None)


def test_writing_keeps_what_was_measured_before_where_nothing_was_accepted_now(
    tmp_path: Path,
) -> None:
    path = tmp_path / "page_lengths.json"
    before = Measurement("notices", 500, 2.0, 616, 1000, None, "2026-12-01")
    write([before], path)
    nothing = Measurement("notices", None, 0.0, 0, 100, "it took 12 s, more than 10", "2026-12-11")
    annexes = Measurement("annexes", 1000, 3.0, 616, None, None, "2026-12-11")

    write([nothing, annexes], path)

    assert load_page_lengths(path) == {"notices": 500, "annexes": 1000}


def test_errors_on_a_big_page_end_that_endpoint_s_ladder_but_not_the_others() -> None:
    def errors_on_big_pages(seen: Seen) -> httpx2.Response | None:
        return httpx2.Response(500) if seen.length >= 500 and seen.kind == "notices" else None

    portal = DatasetPortal(
        records(NOTICES, MANY, 2) + records(ANNEXES, MANY, 2), refuse=errors_on_big_pages
    )

    notices, annexes = measure(portal, NOTICES, ANNEXES)

    assert (notices.length, notices.first_refused) == (250, 500)
    assert notices.refused_because is not None and "500" in notices.refused_because
    assert (annexes.length, annexes.first_refused) == (1000, None)


def test_a_refusal_stops_the_measuring() -> None:
    portal = DatasetPortal(records(NOTICES, MANY, 2), refuse=lambda seen: httpx2.Response(429))

    with pytest.raises(PortalStopped, match="429"):
        measure(portal)
