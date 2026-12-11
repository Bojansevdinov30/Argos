"""The wording guard (ADR-0001): no message catalogue or API text uses a verdict word.

Argos says "Risk Indicator" and "risk", never "corruption", "fraud" or "violation",
in any language. A sentence that needs one of these words has to be reworded.
"""

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from tests.support import catalogues
from tests.support.app import ACCESS_CODE
from tests.support.wording import verdict_words


@pytest.mark.parametrize(
    "text",
    [
        "Corruption risk",
        "a fraudulent Offer",
        "a violation of the law",
        "Корупција",
        "корупциски ризик",
        "корумпиран",
        "измама",
        "Измамник",
        "прекршок",
        "прекршување",
        "превара",
        "кршење на законот",
        "повреда на договорот",
        "korrupsioni",
        "Mashtrim",
        "shkelje",
    ],
)
def test_the_guard_catches_verdict_words_in_every_language(text: str) -> None:
    assert verdict_words(text)


@pytest.mark.parametrize(
    "text",
    [
        "Risk Indicator",
        "индикатор за ризик",
        "Демо: индикатори, не обвинувања",
        "Demo: indicators, not accusations",
        "превод на англиски",
        "one Offer for this Lot",
    ],
)
def test_the_guard_lets_risk_wording_through(text: str) -> None:
    assert verdict_words(text) == []


def test_no_message_catalogue_uses_a_verdict_word() -> None:
    findings = {
        f"{language}:{key}": found
        for language, catalogue in catalogues.load().items()
        for key, text in catalogue.items()
        if (found := verdict_words(text))
    }
    assert findings == {}


def test_no_api_text_uses_a_verdict_word(client: TestClient) -> None:
    texts = {
        "refusal": client.get("/api/meta/freshness").text,
        "wrong code": client.post("/api/session", json={"code": "wrong"}).text,
    }
    client.post("/api/session", json={"code": ACCESS_CODE})
    for path in parameterless_api_routes(client):
        texts[path] = client.get(path).text
    assert "/api/openapi.json" in texts, "the guard must reach the API's own documentation"

    findings = {source: found for source, text in texts.items() if (found := verdict_words(text))}
    assert findings == {}


def parameterless_api_routes(client: TestClient) -> list[str]:
    """Every GET route under /api that needs no path parameters, the API docs included."""
    return [
        route.path
        for route in client.app.routes  # type: ignore[attr-defined]
        if isinstance(route, Route)
        and route.path.startswith("/api/")
        and "{" not in route.path
        and "GET" in (route.methods or set())
    ]
