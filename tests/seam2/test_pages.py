"""Seam 2, pages: the built web app, served at every path outside /api."""

from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from api.settings import Settings
from tests.support.app import open_client


def test_the_web_app_assets_are_served(client: TestClient) -> None:
    assert client.get("/assets/app.js").status_code == 200


def test_every_page_is_the_web_app(client: TestClient, web_dist: Path) -> None:
    index = (web_dist / "index.html").read_text(encoding="utf-8")
    # FastAPI puts a page of its own at /docs/oauth2-redirect unless told not to.
    for path in ["/", "/tenders/42", "/docs/oauth2-redirect"]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.text == index
        # A cached page could point at assets a later deploy has removed.
        assert response.headers["cache-control"] == "no-cache"


def test_an_unknown_api_route_is_a_json_404_not_the_web_app(client: TestClient) -> None:
    response = client.get("/api/no-such-route")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_pages_say_so_when_the_web_app_is_not_built(settings: Settings, tmp_path: Path) -> None:
    with open_client(replace(settings, web_dist=tmp_path / "missing")) as client:
        response = client.get("/")

    assert response.status_code == 503
    assert response.json() == {"detail": "web_app_not_built"}
