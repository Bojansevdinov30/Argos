"""Seam 2, the access gate: without a session, only the gate is open."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import time_machine
from fastapi.testclient import TestClient
from httpx2 import Response

from api.settings import Settings
from tests.support.app import ACCESS_CODE, open_client

# Any API route will do: the gate stands in front of all of them.
AN_API_ROUTE = "/api/openapi.json"
SESSION_COOKIE = "argos_session"


def session_token(client: TestClient) -> str:
    """Enter the right code and take the session cookie's value out of the client."""
    response = client.post("/api/session", json={"code": ACCESS_CODE})
    token = response.cookies[SESSION_COOKIE]
    client.cookies.clear()
    return token


def get_api_with_cookie(client: TestClient, token: str | bytes) -> Response:
    raw = token.encode() if isinstance(token, str) else token
    return client.get(AN_API_ROUTE, headers={b"cookie": b"argos_session=" + raw})


def test_without_a_session_the_api_is_refused(client: TestClient) -> None:
    response = client.get("/api/meta/freshness")

    assert response.status_code == 401
    assert response.json() == {"detail": "session_required"}


def test_the_right_code_grants_a_session_that_opens_the_api(client: TestClient) -> None:
    response = client.post("/api/session", json={"code": ACCESS_CODE})

    assert response.status_code == 204
    assert client.get(AN_API_ROUTE).status_code == 200


def test_surrounding_spaces_around_the_right_code_are_ignored(client: TestClient) -> None:
    response = client.post("/api/session", json={"code": f"  {ACCESS_CODE}\n"})

    assert response.status_code == 204


def test_the_session_cookie_is_http_only_secure_and_same_site(client: TestClient) -> None:
    response = client.post("/api/session", json={"code": ACCESS_CODE})

    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie


@pytest.mark.parametrize(
    "code",
    ["wrong", "", ACCESS_CODE.lower(), ACCESS_CODE[:-1]],
    ids=["wrong", "empty", "wrong-case", "too-short"],
)
def test_a_wrong_code_is_refused_without_a_session(client: TestClient, code: str) -> None:
    response = client.post("/api/session", json={"code": code})

    assert response.status_code == 401
    assert response.json() == {"detail": "wrong_access_code"}
    assert "set-cookie" not in response.headers
    assert client.get(AN_API_ROUTE).status_code == 401


@pytest.mark.parametrize(
    "token",
    [b"", b"garbage", b"1765000000", b"1765000000.deadbeef", "ж.ж".encode()],
    ids=["empty", "garbage", "unsigned", "forged", "non-ascii"],
)
def test_a_session_cookie_the_gate_did_not_issue_is_refused(
    client: TestClient, token: bytes
) -> None:
    assert get_api_with_cookie(client, token).status_code == 401


def test_a_tampered_session_cookie_is_refused(client: TestClient) -> None:
    issued_at, signature = session_token(client).split(".")

    tampered = f"{int(issued_at) + 3600}.{signature}"
    assert get_api_with_cookie(client, tampered).status_code == 401


def test_a_session_lasts_thirty_days(client: TestClient) -> None:
    granted = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    with time_machine.travel(granted, tick=False):
        token = session_token(client)

    with time_machine.travel(granted + timedelta(days=29), tick=False):
        assert get_api_with_cookie(client, token).status_code == 200
    with time_machine.travel(granted + timedelta(days=30, hours=1), tick=False):
        assert get_api_with_cookie(client, token).status_code == 401


def test_a_session_survives_a_restart_of_the_service(
    settings: Settings, client: TestClient
) -> None:
    token = session_token(client)

    with open_client(settings) as restarted:
        assert get_api_with_cookie(restarted, token).status_code == 200


def test_changing_the_access_code_ends_every_session(
    settings: Settings, client: TestClient
) -> None:
    token = session_token(client)

    with open_client(replace(settings, access_code="a-new-shared-code")) as rotated:
        assert get_api_with_cookie(rotated, token).status_code == 401


def test_changing_the_session_secret_ends_every_session(
    settings: Settings, client: TestClient
) -> None:
    token = session_token(client)

    with open_client(replace(settings, session_secret="another-secret-" + "x" * 32)) as rotated:
        assert get_api_with_cookie(rotated, token).status_code == 401
