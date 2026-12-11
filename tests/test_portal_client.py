"""The portal client's politeness, against a fake portal on a virtual clock, never the live site.

It keeps every connection together under one rate ceiling, adapts its rate to how
the portal copes, sends a generic client name, and stops without retrying when the
portal objects: a Cloudflare challenge, a 403 or a 429.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from itertools import cycle, pairwise

import httpx2
import pytest

from scraper.kinds import NOTICE_DETAIL, NOTICES
from scraper.portal import PortalClient, PortalStopped
from tests.support.portal import RECORDED_WINDOW, RECORDING, portal_client, replay
from tests.support.virtual_time import now, run_virtual

ENTITY_ID = "04032da8-b939-4932-b8e7-c92c4c9e93fc"
CHALLENGE_PAGE = b"<!DOCTYPE html><title>Just a moment...</title><div id=challenge-platform>"
DETAIL = NOTICE_DETAIL.request(ENTITY_ID)


def json_response(body: bytes = b"{}") -> httpx2.Response:
    return httpx2.Response(200, headers={"Content-Type": "application/json"}, content=body)


class FakePortal:
    """Answers with the given responses in turn (the last one again once they run out),
    after `latency` virtual seconds, and notes when each request started."""

    def __init__(self, *responses: httpx2.Response | Exception, latency: float = 0.0):
        self.responses = list(responses)
        self.latency = latency
        self.requests: list[httpx2.Request] = []
        self.started: list[float] = []
        self.in_flight = 0
        self.most_in_flight = 0

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        self.started.append(now())
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            await asyncio.sleep(self.latency)
        finally:
            self.in_flight -= 1
        answer = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def client(self, **options: object) -> PortalClient:
        return portal_client(self, **options)

    @property
    def gaps(self) -> list[float]:
        return [later - earlier for earlier, later in pairwise(self.started)]


def fetch_details(portal: FakePortal, count: int, **options: object) -> None:
    """Fetch `count` notice details at once, the way the backfill does."""

    async def run() -> None:
        async with portal.client(**options) as client:
            await asyncio.gather(*(client.fetch(DETAIL) for _ in range(count)))

    run_virtual(run())


def run_client(portal: FakePortal, use: Callable[[PortalClient], Awaitable[object]]) -> None:
    async def run() -> None:
        async with portal.client() as client:
            await use(client)

    run_virtual(run())


def test_the_notices_requests_are_the_ones_the_portal_answered_when_recorded() -> None:
    """The recording is the live portal's own answer to these exact requests."""
    window, length = RECORDED_WINDOW, RECORDING.page_length

    async def run() -> list[bytes]:
        async with portal_client(replay()) as client:
            first = await client.list_page(NOTICES.list_request(window, 0, length))
            second = await client.list_page(NOTICES.list_request(window, length, length))
            details = [
                await client.fetch(NOTICE_DETAIL.request(str(row["Id"])))
                for row in first.rows + second.rows
            ]
            return [r.content for r in [first.response, second.response, *details]]

    contents = run_virtual(run())

    assert contents == [x.content for x in RECORDING.window_exchanges]


@pytest.mark.parametrize(
    ("max_rate", "connections", "latency"),
    [(5.0, 4, 0.0), (5.0, 4, 2.0), (2.0, 1, 0.0), (3.0, 2, 0.6), (5.0, 8, 30.0)],
)
def test_requests_never_go_over_the_rate_ceiling_however_many_connections_are_open(
    max_rate: float, connections: int, latency: float
) -> None:
    portal = FakePortal(json_response(), latency=latency)

    fetch_details(portal, 60, max_rate=max_rate, connections=connections)

    assert len(portal.started) == 60
    assert min(portal.gaps) >= 1 / max_rate - 1e-9


def test_slow_answers_are_fetched_over_several_connections_at_once() -> None:
    portal = FakePortal(json_response(), latency=2.0)

    fetch_details(portal, 40, max_rate=5.0, connections=4)

    assert portal.most_in_flight == 4


def test_one_connection_waits_for_each_answer() -> None:
    portal = FakePortal(json_response(), latency=2.0)

    fetch_details(portal, 5, max_rate=5.0, connections=1)

    assert portal.most_in_flight == 1
    assert portal.gaps == pytest.approx([2.0] * 4)


def test_the_client_sends_a_generic_name_and_nothing_about_a_person() -> None:
    portal = FakePortal(json_response())

    run_client(portal, lambda client: client.fetch(DETAIL))

    headers = portal.requests[0].headers
    assert headers["user-agent"] == "Argos/0.1 (public procurement research)"
    assert not {"from", "referer", "authorization", "cookie"} & set(headers.keys())


@pytest.mark.parametrize(
    ("refusal", "reason"),
    [
        (httpx2.Response(403, headers={"cf-mitigated": "challenge"}), "challenge"),
        (
            httpx2.Response(503, headers={"Content-Type": "text/html"}, content=CHALLENGE_PAGE),
            "challenge",
        ),
        (
            httpx2.Response(200, headers={"Content-Type": "text/html"}, content=CHALLENGE_PAGE),
            "challenge",
        ),
        (httpx2.Response(403, content=b"Forbidden"), "403"),
        (httpx2.Response(429, headers={"Retry-After": "60"}), "429"),
    ],
    ids=["challenge-header", "challenge-page", "challenge-page-200", "403", "429"],
)
def test_the_client_stops_without_retrying_when_the_portal_objects(
    refusal: httpx2.Response, reason: str
) -> None:
    portal = FakePortal(refusal, json_response())

    with pytest.raises(PortalStopped) as stopped:
        run_client(portal, lambda client: client.fetch(DETAIL))

    assert reason in stopped.value.reason
    assert "not retried" in stopped.value.reason
    assert stopped.value.url == DETAIL.url
    assert len(portal.requests) == 1


def test_one_refusal_stops_every_connection() -> None:
    answers = iter([json_response()] * 3 + [httpx2.Response(429)] + [json_response()] * 100)

    async def portal(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(1.0)
        return next(answers)

    async def run() -> None:
        async with portal_client(portal, connections=4) as client:
            await asyncio.gather(*(client.fetch(DETAIL) for _ in range(50)))

    with pytest.raises(PortalStopped, match="429"):
        run_virtual(run())
    assert len(list(answers)) > 90  # Hardly any request was sent after the refusal


@pytest.mark.parametrize(
    "unexpected",
    [httpx2.Response(404), httpx2.Response(200, content=b"<html>maintenance</html>")],
    ids=["404", "not-json"],
)
def test_the_client_stops_without_retrying_on_an_unexpected_answer(
    unexpected: httpx2.Response,
) -> None:
    portal = FakePortal(unexpected, json_response())

    with pytest.raises(PortalStopped, match="not retried"):
        run_client(portal, lambda client: client.fetch(DETAIL))

    assert len(portal.requests) == 1


def test_the_client_stops_after_repeated_errors() -> None:
    portal = FakePortal(httpx2.Response(502), httpx2.ConnectError("refused"), httpx2.Response(500))

    with pytest.raises(PortalStopped) as stopped:
        run_client(portal, lambda client: client.fetch(DETAIL))

    assert len(portal.requests) == 3
    assert "3 errors in a row" in stopped.value.reason
    first_wait, second_wait = portal.gaps  # It backed off between the tries,
    assert 1 < first_wait < second_wait  # longer each time.


def test_the_client_stops_when_errors_keep_coming_back_between_successes() -> None:
    answers = cycle([httpx2.Response(502), httpx2.Response(502), json_response()])
    requests: list[httpx2.Request] = []

    def flapping_portal(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return next(answers)

    async def run() -> None:
        async with portal_client(flapping_portal) as client:
            for _ in range(100):
                await client.fetch(DETAIL)

    with pytest.raises(PortalStopped) as stopped:
        run_virtual(run())

    assert "10 errors" in stopped.value.reason
    assert len(requests) == 14  # Four rounds of two errors and a success, then two errors


def test_errors_scattered_over_a_long_run_do_not_stop_it() -> None:
    """One passing error every 20 requests, over 600: never 10 within 100 requests."""
    answers = cycle([httpx2.Response(502)] + [json_response()] * 19)
    requests: list[httpx2.Request] = []

    def portal(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return next(answers)

    async def run() -> None:
        async with portal_client(portal) as client:
            for _ in range(600):
                await client.fetch(DETAIL)

    run_virtual(run())

    assert len(requests) == 632  # 600 answers, and 32 errors each tried again once


def test_the_client_gets_over_a_passing_error() -> None:
    portal = FakePortal(httpx2.ReadTimeout("slow"), json_response(b'{"Id":"x"}'))
    responses = []

    async def use(client: PortalClient) -> None:
        responses.append(await client.fetch(DETAIL))

    run_client(portal, use)

    assert responses[0].content == b'{"Id":"x"}'
    assert len(portal.requests) == 2


class ScriptedPortal(FakePortal):
    """Answers request n with script(n): a response, or a (response, latency) pair."""

    def __init__(self, script: Callable[[int], httpx2.Response | tuple[httpx2.Response, float]]):
        super().__init__(json_response())
        self.script = script

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        number = len(self.requests)
        self.requests.append(request)
        self.started.append(now())
        answer = self.script(number)
        response, latency = answer if isinstance(answer, tuple) else (answer, 0.05)
        await asyncio.sleep(latency)
        return response


def test_the_rate_starts_low_and_rises_to_the_ceiling_while_answers_stay_healthy() -> None:
    portal = FakePortal(json_response(), latency=0.05)

    fetch_details(portal, 80, max_rate=5.0, connections=4)

    gaps = portal.gaps
    assert gaps[0] == pytest.approx(1.0)  # One request per second to begin with
    assert gaps[-10:] == pytest.approx([0.2] * 10)  # The ceiling, once the portal coped
    assert all(later <= earlier + 1e-9 for earlier, later in pairwise(gaps))


def test_a_5xx_halves_the_rate() -> None:
    portal = ScriptedPortal(lambda n: httpx2.Response(502) if n == 60 else json_response())

    fetch_details(portal, 70, max_rate=5.0, connections=1)

    before, after = portal.gaps[50:59], portal.gaps[62:68]
    assert before == pytest.approx([0.2] * len(before))
    assert after == pytest.approx([0.4] * len(after))


def test_a_slow_answer_halves_the_rate() -> None:
    portal = ScriptedPortal(lambda n: (json_response(), 15.0) if n == 60 else json_response())

    fetch_details(portal, 70, max_rate=5.0, connections=1)

    before, after = portal.gaps[50:59], portal.gaps[61:68]
    assert before == pytest.approx([0.2] * len(before))
    assert after == pytest.approx([0.4] * len(after))


class ArchivePortal:
    """The portal's archive handler: the archive year lives in the ASP.NET session, which
    the first answer opens. Setting it needs the session cookie and a Content-Length."""

    def __init__(self, *, obeys: bool = True) -> None:
        self.obeys = obeys
        self.sessions: dict[str, int] = {}
        self.calls: list[tuple[str, str | None, str | None]] = []  # action, cookie, length

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        cookie = request.headers.get("cookie")
        session = cookie.split("=", 1)[1] if cookie else None
        headers = {}
        if session is None:
            session = f"session-{len(self.sessions)}"
            self.sessions[session] = 0
            headers["Set-Cookie"] = f"ASP.NET_SessionId={session}; path=/; HttpOnly"
        action = request.url.params.get("action")
        length = request.headers.get("content-length")
        self.calls.append((str(action or request.url.path), cookie, length))
        if action == "set":
            if cookie is None or request.headers.get("content-length") is None:
                return httpx2.Response(411)
            if self.obeys:
                self.sessions[session] = int(request.url.params["archiveYear"])
            return httpx2.Response(200, headers=headers, content=b"")
        if action == "getCurrentYear":
            return httpx2.Response(200, headers=headers, json=self.sessions[session])
        return httpx2.Response(200, headers=headers, json={"year": self.sessions[session]})


def test_an_archive_year_is_set_in_the_portal_session_that_every_request_then_uses() -> None:
    portal = ArchivePortal()
    years = []

    async def run() -> None:
        async with portal_client(portal, connections=4) as client:
            await client.use_archive_year(2020)
            for _ in range(3):
                years.append(json.loads((await client.fetch(DETAIL)).content)["year"])
            await client.use_archive_year(None)
            years.append(json.loads((await client.fetch(DETAIL)).content)["year"])

    run_virtual(run())

    assert years == [2020, 2020, 2020, 0]
    assert len(portal.sessions) == 1  # One session, shared by every connection
    sets = [call for call in portal.calls if call[0] == "set"]
    assert [length for _, _, length in sets] == ["0", "0"]


def test_the_client_stops_when_the_archive_year_does_not_change() -> None:
    async def run() -> None:
        async with portal_client(ArchivePortal(obeys=False)) as client:
            await client.use_archive_year(2021)

    with pytest.raises(PortalStopped, match="archive year 2021"):
        run_virtual(run())
