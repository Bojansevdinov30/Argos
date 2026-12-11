"""The e-nabavki portal client: the politeness rules, the archive-year session and list pages.

Interface: `PortalClient.fetch(request)` sends one request and returns the raw
response, and `list_page(request)` also reads the rows and the total off a list
page. Everything they return goes unchanged into the snapshot log. Which requests
to make for each record kind is `scraper.kinds`' business.

Politeness, decided on 11 December 2026 for the demo deadline (it supersedes the
spec's "at most 1 request per 2 s"):
- Up to `connections` requests at a time (default 4), all under one shared rate
  ceiling (default 5 requests per second): no two requests start closer together
  than the ceiling allows, however many connections are open.
- The rate adapts. It starts at 1 request per second and rises towards the ceiling
  while answers stay healthy. A 5xx, a network failure or an answer slower than
  10 seconds halves it.
- A generic client name. Nothing sent identifies a person. The only cookie is the
  portal's own session cookie, which the archive years need.
- It stops, without retrying, on a Cloudflare challenge, a 403 or a 429, and then
  every connection stops. It also stops after repeated errors: three in a row, or
  ten among its last hundred requests, successes between them or not. Errors
  scattered over a long run don't stop it. It never tries to get around a block: no
  proxies, no IP rotation.
"""

import asyncio
import json
import math
from collections import deque
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self

import httpx2

SOURCE = "e-nabavki"
BASE_URL = "https://e-nabavki.gov.mk/"
ARCHIVE_HANDLER_URL = f"{BASE_URL}Common/Handlers/ArchiveHandler.ashx"

USER_AGENT = "Argos/0.1 (public procurement research)"
DEFAULT_MAX_RATE = 5.0  # requests per second, over all connections together
DEFAULT_CONNECTIONS = 4
START_RATE = 1.0  # requests per second, before the portal has shown how it copes
MIN_RATE = 0.2  # requests per second: halving never goes below this
RAMP_AFTER = 10  # healthy answers in a row before the rate rises
RAMP_FACTOR = 1.5
SLOW = 10.0  # seconds: an answer slower than this halves the rate
MAX_ATTEMPTS = 3  # tries per request when the portal fails with a 5xx or the network fails
MAX_ERRORS = 10  # errors among the last ERROR_WINDOW requests that stop it, successes or not
ERROR_WINDOW = 100
TIMEOUT = 120.0  # seconds: the largest list pages take a while

FORM = "application/x-www-form-urlencoded; charset=UTF-8"
JSON = "application/json; charset=UTF-8"
# Markers of a Cloudflare challenge page, for when the cf-mitigated header is missing.
_CHALLENGE_MARKERS = (b"challenge-platform", b"cf-chl", b"Just a moment")


@dataclass(frozen=True)
class DateWindow:
    """A range of days, both ends included."""

    first: date
    last: date

    def __post_init__(self) -> None:
        if self.first > self.last:
            raise ValueError(f"The window starts ({self.first}) after it ends ({self.last}).")

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1

    def halves(self) -> tuple["DateWindow", "DateWindow"]:
        """The window cut in two, the later half first. It must span at least two days."""
        middle = self.first + timedelta(days=self.days // 2)
        return DateWindow(middle, self.last), DateWindow(self.first, middle - timedelta(days=1))

    def __str__(self) -> str:
        return str(self.first) if self.days == 1 else f"{self.first} to {self.last}"


@dataclass(frozen=True)
class Request:
    """One POST to the portal, exactly as it is sent."""

    url: str
    body: str
    content_type: str


@dataclass(frozen=True)
class RawResponse:
    """One response from a public source, exactly as it arrived."""

    source: str
    url: str
    request_body: str
    fetched_at: datetime
    content: bytes


@dataclass(frozen=True)
class ListPage:
    """A page of a list endpoint: the raw response, and what it says."""

    response: RawResponse
    rows: list[dict[str, Any]]
    total: int  # Records matching the search, on every page together


class PortalStopped(Exception):
    """The client stopped fetching: the portal objected, or kept failing."""

    def __init__(self, url: str, reason: str, *, refused: bool = False) -> None:
        super().__init__(f"Stopped at {url}: {reason}.")
        self.url = url
        self.reason = reason
        self.refused = refused  # The portal objected: a challenge, a 403 or a 429


class _Pace:
    """Spaces request starts at least 1/rate apart. The rate starts low, rises towards
    the ceiling while answers are healthy, and halves when the portal strains."""

    def __init__(self, ceiling: float) -> None:
        self.ceiling = ceiling
        self.rate = min(START_RATE, ceiling)
        self._next_start = -math.inf
        self._healthy = 0

    async def turn(self) -> None:
        """Wait for this request's turn, and book it before waiting, so turns never overlap."""
        now = asyncio.get_running_loop().time()
        start = max(now, self._next_start)
        self._next_start = start + 1 / self.rate
        if start > now:
            await asyncio.sleep(start - now)

    def healthy(self) -> None:
        self._healthy += 1
        if self._healthy >= RAMP_AFTER:
            self._healthy = 0
            self.rate = min(self.ceiling, self.rate * RAMP_FACTOR)

    def strained(self) -> None:
        self._healthy = 0
        self.rate = max(MIN_RATE, self.rate / 2)


class PortalClient:
    """Fetches raw responses from e-nabavki over a few connections, under one rate ceiling.

    `transport` is there for tests, which replay recorded responses and never reach
    the live site.
    """

    def __init__(
        self,
        *,
        max_rate: float = DEFAULT_MAX_RATE,
        connections: int = DEFAULT_CONNECTIONS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if max_rate <= 0:
            raise ValueError("The rate ceiling must be above 0 requests per second.")
        if connections < 1:
            raise ValueError("The client needs at least one connection.")
        self._pace = _Pace(max_rate)
        self.connections = connections
        self._connections = asyncio.Semaphore(connections)
        # For each of the last ERROR_WINDOW requests: whether it failed (5xx or network)
        self._failed: deque[bool] = deque(maxlen=ERROR_WINDOW)
        self._stopped: PortalStopped | None = None  # Once set, every request raises it
        self._archive_year: int | None = None
        self._http = httpx2.AsyncClient(
            transport=transport,
            headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"},
            timeout=TIMEOUT,
            limits=httpx2.Limits(max_connections=connections),
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def rate(self) -> float:
        """The rate the client is running at now, in requests per second."""
        return self._pace.rate

    async def fetch(self, request: Request) -> RawResponse:
        """Send the request and return the portal's answer, once it is a JSON 200."""
        response, fetched_at = await self._send(
            request.url, request.body.encode(), request.content_type
        )
        try:
            _check_success(request.url, response)
        except PortalStopped as stop:
            raise self._stop(stop) from None
        return RawResponse(SOURCE, request.url, request.body, fetched_at, response.content)

    async def list_page(self, request: Request) -> ListPage:
        """Fetch a page of a list endpoint and read its rows and total."""
        response = await self.fetch(request)
        try:
            rows, total = _list_rows(response)
        except PortalStopped as stop:
            raise self._stop(stop) from None
        return ListPage(response, rows, total)

    async def use_archive_year(self, year: int | None) -> None:
        """Point the session at an archive year (2008–2022), or back at the current
        period (None). The portal keeps the year in its session, so every request
        afterwards, on every connection, reads that year until it changes again."""
        if year == self._archive_year:
            return
        current = f"{ARCHIVE_HANDLER_URL}?action=getCurrentYear"
        if not self._http.cookies:
            await self._handler(current)  # The answer opens the session.
        await self._handler(f"{ARCHIVE_HANDLER_URL}?action=set&archiveYear={year or 0}")
        if (await self._handler(current)).strip() != str(year or 0).encode():
            raise self._stop(
                PortalStopped(current, f"the session did not switch to archive year {year}")
            )
        self._archive_year = year

    async def _handler(self, url: str) -> bytes:
        """A call to the archive handler: an empty POST, which the portal answers in plain text."""
        response, _ = await self._send(url, b"", None)
        if response.status_code != 200:
            raise self._stop(PortalStopped(url, f"unexpected HTTP {response.status_code}"))
        return response.content

    async def _send(
        self, url: str, body: bytes, content_type: str | None
    ) -> tuple[httpx2.Response, datetime]:
        """Send one POST under the politeness rules; retry a 5xx or a network failure.

        Returns the response and when the request was sent."""
        headers = {"Content-Type": content_type} if content_type else {}
        failures: list[str] = []
        loop = asyncio.get_running_loop()
        while True:
            async with self._connections:
                if self._stopped is not None:
                    raise self._stopped
                await self._pace.turn()
                if self._stopped is not None:
                    raise self._stopped
                started, sent_at = loop.time(), datetime.now(UTC)
                try:
                    response = await self._http.post(url, content=body, headers=headers)
                except httpx2.TransportError as error:
                    failures.append(type(error).__name__)
                else:
                    if (refusal := _refusal(response)) is not None:
                        raise self._stop(
                            PortalStopped(url, f"{refusal}; not retried", refused=True)
                        )
                    if response.status_code < 500:
                        self._failed.append(False)
                        if loop.time() - started > SLOW:
                            self._pace.strained()
                        else:
                            self._pace.healthy()
                        return response, sent_at
                    failures.append(f"HTTP {response.status_code}")
            self._pace.strained()
            self._failed.append(True)
            if (errors := sum(self._failed)) >= MAX_ERRORS:
                raise self._stop(
                    PortalStopped(
                        url,
                        f"{errors} errors among its last {len(self._failed)} requests,"
                        f" the last {failures[-1]}",
                    )
                )
            if len(failures) >= MAX_ATTEMPTS:
                raise self._stop(
                    PortalStopped(url, f"{len(failures)} errors in a row ({', '.join(failures)})")
                )
            await asyncio.sleep(2.0 ** len(failures))  # Back off before trying again.

    def _stop(self, stop: PortalStopped) -> PortalStopped:
        """Stop every connection: requests already sent finish, no new one starts."""
        if self._stopped is None:
            self._stopped = stop
        return stop


def notice_page(entity_id: str, procedure_type_id: int | None) -> str:
    """The notice's page on the portal, as the portal's own notices grid links to it."""
    procedure_type = f"/{procedure_type_id}" if procedure_type_id is not None else ""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie/{entity_id}{procedure_type}"


def compact_json(value: object) -> str:
    """JSON the way the portal's own scripts send it (JSON.stringify): no spaces."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _refusal(response: httpx2.Response) -> str | None:
    """Why the portal refused us, if it did: a challenge, a block or a rate limit."""
    if response.headers.get("cf-mitigated", "").lower() == "challenge" or (
        "html" in response.headers.get("content-type", "")
        and any(marker in response.content for marker in _CHALLENGE_MARKERS)
    ):
        return "a Cloudflare challenge"
    if response.status_code == 403:
        return "HTTP 403, access refused"
    if response.status_code == 429:
        return "HTTP 429, too many requests"
    return None


def _check_success(url: str, response: httpx2.Response) -> None:
    """Stop on anything but a JSON 200: an unexpected answer is no time to keep going."""
    if response.status_code != 200:
        raise PortalStopped(url, f"unexpected HTTP {response.status_code}; not retried")
    try:
        json.loads(response.content)
    except ValueError:
        raise PortalStopped(url, "the response was not JSON; not retried") from None


def _list_rows(page: RawResponse) -> tuple[list[dict[str, Any]], int]:
    try:
        body = json.loads(page.content)
        rows, total = body["data"], int(body["recordsFiltered"])
        if not isinstance(rows, list) or not all(
            isinstance(row, dict) and row.get("Id") for row in rows
        ):
            raise TypeError("a row without an Id")
    except (KeyError, TypeError, ValueError):
        raise PortalStopped(page.url, "the list did not have its usual shape") from None
    return rows, total
