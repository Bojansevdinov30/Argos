"""The e-nabavki portal, replayed from recorded responses: tests never reach the live site.

The recordings in tests/fixtures/e_nabavki/ are real portal responses with personal
data masked (tests/fixtures/record_e_nabavki.py records them). A replayed portal
answers exactly the requests that were recorded and fails the test on any other.
Everything runs on a virtual clock (tests/support/virtual_time.py), so the client's
rate ceiling costs no real time.
"""

import json
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import Engine

import pipeline
import scraper
from db import REPO_ROOT
from scraper import snapshot_log
from scraper.kinds import NOTICE_DETAIL
from scraper.portal import DateWindow, PortalClient
from tests.support.virtual_time import run_virtual

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "e_nabavki"
NOTICES = FIXTURES / "notices"


@dataclass(frozen=True)
class Exchange:
    url: str
    request_body: str
    content: bytes

    def json(self) -> Any:
        return json.loads(self.content)


@dataclass(frozen=True)
class Recording:
    window: DateWindow | None  # None for a kind the portal cannot filter by date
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
    window = index["window"]
    return Recording(
        window=(
            DateWindow(date.fromisoformat(window["first"]), date.fromisoformat(window["last"]))
            if window
            else None
        ),
        page_length=index["page_length"],
        extra_notices=tuple(index.get("extra_notices", ())),
        exchanges=tuple(
            Exchange(item["url"], item["request_body"], (directory / item["response"]).read_bytes())
            for item in index["exchanges"]
        ),
    )


def recorded_kinds() -> list[str]:
    """The record kinds with a recording of their own, notices included."""
    return sorted(path.parent.name for path in FIXTURES.glob("*/exchanges.json"))


def _dated(recording: Recording) -> DateWindow:
    if recording.window is None:
        raise ValueError("The notices recording has no window")
    return recording.window


RECORDING = load_recording()
RECORDED_WINDOW = _dated(RECORDING)  # The notices recording's window

Handler = (
    Callable[[httpx2.Request], httpx2.Response]
    | Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]
)


def portal_client(handler: Handler, **options: Any) -> PortalClient:
    """A client whose requests go to `handler` instead of the network."""
    return PortalClient(transport=httpx2.MockTransport(handler), **options)


def replay(*recordings: Recording) -> Callable[[httpx2.Request], httpx2.Response]:
    """A handler that answers each recorded request with its recorded response."""
    responses = {
        (e.url, e.request_body): e.content
        for recording in recordings or (RECORDING,)
        for e in recording.exchanges
    }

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
    """A client for the recorded portal."""
    return portal_client(replay(), **options)


def fetch_recorded_notices(engine: Engine) -> None:
    """Fetch the recorded window, and the extra notices, into the snapshot log."""

    async def fetch() -> None:
        async with recorded_portal() as portal:
            await scraper.fetch_notices(
                engine, portal, RECORDED_WINDOW, page_length=RECORDING.page_length
            )
            for entity_id in RECORDING.extra_notices:
                response = await portal.fetch(NOTICE_DETAIL.request(entity_id))
                with engine.begin() as connection:
                    snapshot_log.record(connection, response)

    run_virtual(fetch())


def load_recorded_notices(engine: Engine) -> None:
    """Fill the database the way production does: fetch the recordings, then run the pipeline."""
    fetch_recorded_notices(engine)
    pipeline.run(engine)
