"""The e-nabavki portal, replayed from recorded responses: tests never reach the live site.

The recordings in tests/fixtures/e_nabavki/ are real portal responses with personal
data masked (tests/fixtures/record_e_nabavki.py records them). A replayed portal
answers exactly the requests that were recorded and fails the test on any other.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import Engine

import pipeline
import scraper
from db import REPO_ROOT
from scraper import snapshot_log
from scraper.portal import DateWindow, PortalClient

NOTICES = REPO_ROOT / "tests" / "fixtures" / "e_nabavki" / "notices"


@dataclass(frozen=True)
class Exchange:
    url: str
    request_body: str
    content: bytes

    def json(self) -> Any:
        return json.loads(self.content)


@dataclass(frozen=True)
class Recording:
    window: DateWindow
    page_length: int
    extra_notices: tuple[str, ...]
    exchanges: tuple[Exchange, ...]

    def notice(self, notice_number: str) -> Exchange:
        """The recorded detail record of the notice with this number."""
        for exchange in self.exchanges:
            body = exchange.json()
            if isinstance(body, dict) and body.get("DecisionNumber") == notice_number:
                return exchange
        raise KeyError(notice_number)

    @property
    def window_exchanges(self) -> tuple[Exchange, ...]:
        """What fetching the window gets: everything but the extra notices."""
        return self.exchanges[: len(self.exchanges) - len(self.extra_notices)]


def load_recording(directory: Path = NOTICES) -> Recording:
    index = json.loads((directory / "exchanges.json").read_text(encoding="utf-8"))
    return Recording(
        window=DateWindow(
            date.fromisoformat(index["window"]["first"]),
            date.fromisoformat(index["window"]["last"]),
        ),
        page_length=index["page_length"],
        extra_notices=tuple(index["extra_notices"]),
        exchanges=tuple(
            Exchange(item["url"], item["request_body"], (directory / item["response"]).read_bytes())
            for item in index["exchanges"]
        ),
    )


RECORDING = load_recording()


@dataclass
class FakeClock:
    """A monotonic clock that only moves when someone sleeps on it."""

    now: float = 1000.0
    slept: list[float] = field(default_factory=list)

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


Handler = Callable[[httpx2.Request], httpx2.Response]


def portal_client(handler: Handler, clock: FakeClock | None = None, **options: Any) -> PortalClient:
    """A client whose requests go to `handler` instead of the network, on a fake clock."""
    clock = clock or FakeClock()
    return PortalClient(
        transport=httpx2.MockTransport(handler), clock=clock, sleep=clock.sleep, **options
    )


def replay(recording: Recording = RECORDING) -> Handler:
    """A handler that answers each recorded request with its recorded response."""
    responses = {(e.url, e.request_body): e.content for e in recording.exchanges}

    def handle(request: httpx2.Request) -> httpx2.Response:
        key = (str(request.url), request.content.decode())
        if key not in responses:
            raise AssertionError(f"No recorded response for {key[0]} with body {key[1]!r}")
        return httpx2.Response(
            200,
            headers={"Content-Type": "application/json; charset=utf-8"},
            content=responses[key],
        )

    return handle


def recorded_portal(**options: Any) -> PortalClient:
    """A client for the recorded portal, paging the way the recording did."""
    return portal_client(replay(), page_length=RECORDING.page_length, **options)


def fetch_recorded_notices(engine: Engine) -> None:
    """Fetch the recorded window, and the extra notices, into the snapshot log."""
    with recorded_portal() as portal:
        scraper.fetch_notices(engine, portal, RECORDING.window)
        for entity_id in RECORDING.extra_notices:
            with engine.begin() as connection:
                snapshot_log.record(connection, portal.notice(entity_id))


def load_recorded_notices(engine: Engine) -> None:
    """Fill the database the way production does: fetch the recordings, then run the pipeline."""
    fetch_recorded_notices(engine)
    pipeline.run(engine)
