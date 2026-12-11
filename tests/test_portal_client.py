"""The portal client's politeness, against a fake portal and a fake clock, never the live site.

It keeps under its rate ceiling, sends a generic client name, and stops without
retrying when the portal objects: a Cloudflare challenge, a 403 or a 429.
"""

from datetime import date
from itertools import cycle, pairwise

import httpx2
import pytest

from scraper.portal import DateWindow, PortalStopped
from tests.support.portal import RECORDING, FakeClock, portal_client, recorded_portal, replay

ENTITY_ID = "04032da8-b939-4932-b8e7-c92c4c9e93fc"
CHALLENGE_PAGE = b"<!DOCTYPE html><title>Just a moment...</title><div id=challenge-platform>"


def json_response(body: bytes = b"{}") -> httpx2.Response:
    return httpx2.Response(200, headers={"Content-Type": "application/json"}, content=body)


class FakePortal:
    """Answers with the given responses in turn (the last one again once they run out)."""

    def __init__(self, *responses: httpx2.Response | Exception, clock: FakeClock | None = None):
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []
        self.clock = clock or FakeClock()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def client(self, **options: object):
        return portal_client(self, self.clock, **options)


def test_the_notices_of_a_window_are_every_list_page_then_every_detail() -> None:
    with recorded_portal() as portal:
        responses = list(portal.notices(RECORDING.window))

    assert [(r.url, r.request_body, r.content) for r in responses] == [
        (x.url, x.request_body, x.content) for x in RECORDING.window_exchanges
    ]
    assert {r.source for r in responses} == {"e-nabavki"}


@pytest.mark.parametrize(("max_rate", "latency"), [(4.0, 0.05), (2.0, 0.0), (4.0, 0.6)])
def test_requests_never_go_over_the_rate_ceiling(max_rate: float, latency: float) -> None:
    clock = FakeClock()
    started: list[float] = []
    answer = replay()

    def slow_portal(request: httpx2.Request) -> httpx2.Response:
        started.append(clock())
        clock.now += latency
        return answer(request)

    with portal_client(
        slow_portal, clock, max_rate=max_rate, page_length=RECORDING.page_length
    ) as portal:
        list(portal.notices(RECORDING.window))

    gaps = [later - earlier for earlier, later in pairwise(started)]
    assert len(started) == len(RECORDING.window_exchanges)
    # Never faster than the ceiling, and no slower than the ceiling or the portal makes it.
    assert gaps == pytest.approx([max(1 / max_rate, latency)] * len(gaps))


def test_the_client_sends_a_generic_name_and_nothing_about_a_person() -> None:
    portal = FakePortal(json_response())

    with portal.client() as client:
        client.notice(ENTITY_ID)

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

    with portal.client() as client, pytest.raises(PortalStopped) as stopped:
        list(client.notices(DateWindow(date(2026, 12, 5), date(2026, 12, 5))))

    assert reason in stopped.value.reason
    assert "not retried" in stopped.value.reason
    assert len(portal.requests) == 1
    assert portal.clock.slept == []


@pytest.mark.parametrize(
    "unexpected",
    [httpx2.Response(404), httpx2.Response(200, content=b"<html>maintenance</html>")],
    ids=["404", "not-json"],
)
def test_the_client_stops_without_retrying_on_an_unexpected_answer(
    unexpected: httpx2.Response,
) -> None:
    portal = FakePortal(unexpected, json_response())

    with portal.client() as client, pytest.raises(PortalStopped, match="not retried"):
        client.notice(ENTITY_ID)

    assert len(portal.requests) == 1


def test_the_client_stops_after_repeated_errors() -> None:
    portal = FakePortal(httpx2.Response(502), httpx2.ConnectError("refused"), httpx2.Response(500))

    with portal.client() as client, pytest.raises(PortalStopped) as stopped:
        client.notice(ENTITY_ID)

    assert len(portal.requests) == 3
    assert "3 errors in a row" in stopped.value.reason
    first_wait, second_wait = portal.clock.slept  # It backed off between the tries,
    assert 0 < first_wait < second_wait  # longer each time.


def test_the_client_stops_when_errors_keep_coming_back_between_successes() -> None:
    answers = cycle([httpx2.Response(502), httpx2.Response(502), json_response()])
    requests: list[httpx2.Request] = []

    def flapping_portal(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return next(answers)

    with portal_client(flapping_portal) as client, pytest.raises(PortalStopped) as stopped:
        for _ in range(100):
            client.notice(ENTITY_ID)

    assert "10 errors" in stopped.value.reason
    assert len(requests) == 14  # Four rounds of two errors and a success, then two errors


def test_the_client_gets_over_a_passing_error() -> None:
    portal = FakePortal(httpx2.ReadTimeout("slow"), json_response(b'{"Id":"x"}'))

    with portal.client() as client:
        response = client.notice(ENTITY_ID)

    assert response.content == b'{"Id":"x"}'
    assert len(portal.requests) == 2


def test_a_window_cannot_end_before_it_starts() -> None:
    with pytest.raises(ValueError, match="after it ends"):
        DateWindow(date(2026, 12, 6), date(2026, 12, 5))
