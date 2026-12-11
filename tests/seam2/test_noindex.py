"""Seam 2: every response tells search engines to stay away (ADR-0001: the demo is hidden)."""

import re
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from api.app import create_app
from api.settings import Settings
from tests.support.app import ACCESS_CODE


def says_noindex(response: Response) -> bool:
    return "noindex" in directives(response.headers.get("x-robots-tag", ""))


def meta_says_noindex(html: str) -> bool:
    tag = re.search(r'<meta name="robots" content="([^"]*)"', html)
    return tag is not None and "noindex" in directives(tag.group(1))


def directives(robots: str) -> set[str]:
    return {directive.strip().lower() for directive in robots.split(",")}


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/", None),
        ("GET", "/gate", None),
        ("GET", "/assets/app.js", None),
        ("GET", "/api/meta/freshness", None),
        ("POST", "/api/session", {"code": "wrong"}),
        ("POST", "/api/session", {"code": ACCESS_CODE}),
        ("POST", "/api/session", {}),
    ],
    ids=["page", "gate", "asset", "api", "wrong-code", "right-code", "malformed"],
)
def test_every_response_without_a_session_says_noindex(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    assert says_noindex(client.request(method, path, json=body))


@pytest.mark.parametrize(
    "path", ["/", "/tenders/42", "/api/meta/freshness", "/api/openapi.json", "/api/no-such-route"]
)
def test_every_response_with_a_session_says_noindex(signed_in: TestClient, path: str) -> None:
    assert says_noindex(signed_in.get(path))


def test_the_api_docs_page_has_the_robots_meta_tag(signed_in: TestClient) -> None:
    """The web app's page has the tag in web/index.html, which the browser tests check."""
    response = signed_in.get("/api/docs")

    assert response.status_code == 200
    assert meta_says_noindex(response.text)


def test_even_a_server_error_says_noindex(settings: Settings) -> None:
    nothing_listens = settings.database_url.set(host="127.0.0.1", port=1)
    database_down = replace(settings, database_url=nothing_listens)
    app = create_app(database_down)
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        client.post("/api/session", json={"code": ACCESS_CODE})
        response = client.get("/api/meta/freshness")

    assert response.status_code == 500
    assert says_noindex(response)
