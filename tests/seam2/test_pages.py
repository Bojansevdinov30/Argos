"""Seam 2, pages: the built web app is served only behind the gate."""

from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from api.settings import Settings
from tests.support.app import ACCESS_CODE, open_client


def test_without_a_session_a_page_redirects_to_the_gate(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 303
    assert response.headers["location"] == "/gate"


def test_the_gate_remembers_the_page_the_visitor_asked_for(client: TestClient) -> None:
    response = client.get("/tenders/42?lot=2")

    assert response.status_code == 303
    assert response.headers["location"] == "/gate?next=%2Ftenders%2F42%3Flot%3D2"


def test_without_a_session_other_requests_to_pages_are_refused(client: TestClient) -> None:
    assert client.post("/tenders/42").status_code == 401


def test_the_gate_page_and_the_web_app_assets_are_open(client: TestClient, web_dist: Path) -> None:
    gate = client.get("/gate")
    assert gate.status_code == 200
    assert gate.text == (web_dist / "index.html").read_text(encoding="utf-8")

    assert client.get("/assets/app.js").status_code == 200


def test_with_a_session_every_page_is_the_web_app(signed_in: TestClient, web_dist: Path) -> None:
    index = (web_dist / "index.html").read_text(encoding="utf-8")
    # FastAPI puts a page of its own at /docs/oauth2-redirect unless told not to.
    for path in ["/", "/tenders/42", "/docs/oauth2-redirect"]:
        response = signed_in.get(path)
        assert response.status_code == 200
        assert response.text == index
        # A cached page could point at assets a later deploy has removed.
        assert response.headers["cache-control"] == "no-cache"


def test_an_unknown_api_route_is_a_json_404_not_the_web_app(signed_in: TestClient) -> None:
    response = signed_in.get("/api/no-such-route")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_pages_say_so_when_the_web_app_is_not_built(settings: Settings, tmp_path: Path) -> None:
    with open_client(replace(settings, web_dist=tmp_path / "missing")) as client:
        client.post("/api/session", json={"code": ACCESS_CODE})
        response = client.get("/")

    assert response.status_code == 503
    assert response.json() == {"detail": "web_app_not_built"}
