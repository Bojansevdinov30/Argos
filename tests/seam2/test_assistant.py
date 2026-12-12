"""Seam 2, the ARGOS AI assistant: questions about the sandbox, answered by a stand-in for
the team's Qwen model, with the graph each answer points at checked against the sandbox."""

import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from api.assistant import AssistantUnavailable, Message, Qwen


class FakeModel:
    """Answers with the replies it was given, and keeps what it was sent."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.sent: list[list[Message]] = []

    def __call__(self, messages: list[Message]) -> str:
        self.sent.append(messages)
        return self.replies.pop(0)


def reply(answer: str, show: dict[str, str | None] | None) -> str:
    return json.dumps({"answer": answer, "show": show}, ensure_ascii=False)


def ask(client: TestClient, question: str, **context: str) -> dict:  # type: ignore[type-arg]
    response = client.post(
        "/api/assistant/chat",
        json={"messages": [{"role": "user", "content": question}], "language": "en", **context},
    )
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_without_a_model_key_the_assistant_says_it_is_not_set_up(client: TestClient) -> None:
    response = client.post(
        "/api/assistant/chat", json={"messages": [{"role": "user", "content": "Hi"}]}
    )

    assert response.status_code == 503


def test_the_model_gets_the_sandbox_and_its_answer_opens_the_pair_on_the_graph(
    client: TestClient,
) -> None:
    model = FakeModel(
        "<think>b2 and s3 share a tender.</think>\n```json\n"
        + reply(
            "**Општина Бета** and **Омега Градба** are linked.",
            {
                "tender_id": "t016",
                "from_id": "s3",
                "to_id": "b2",
            },
        )
        + "\n```"
    )
    client.app.state.complete = model  # type: ignore[attr-defined]

    answer = ask(client, "What links Општина Бета and Омега Градба?", tender_id="t016")

    assert answer["answer"] == "**Општина Бета** and **Омега Градба** are linked."
    # The pair comes back the way round the Tender lists it.
    assert answer["focus"] == {"tender_id": "t016", "from_id": "b2", "to_id": "s3"}
    [system, question] = model.sent[0]
    assert system["role"] == "system"
    assert "СИН-016/2026" in system["content"]
    assert "Ана Петровска" in system["content"]
    assert "Write the answer in English" in system["content"]
    assert "looking at tender t016" in system["content"]
    assert question == {"role": "user", "content": "What links Општина Бета and Омега Градба?"}


def test_a_pair_asked_for_in_the_wrong_tender_opens_one_where_it_is_a_connection(
    client: TestClient,
) -> None:
    # t003 has no b2–s3 connection; t022, on the visitor's screen, has one.
    client.app.state.complete = FakeModel(  # type: ignore[attr-defined]
        reply("Linked.", {"tender_id": "t003", "from_id": "b2", "to_id": "s3"})
    )

    answer = ask(client, "Link?", tender_id="t022")

    assert answer["focus"] == {"tender_id": "t022", "from_id": "b2", "to_id": "s3"}


def test_a_pair_the_sandbox_does_not_connect_lights_nothing(client: TestClient) -> None:
    client.app.state.complete = FakeModel(  # type: ignore[attr-defined]
        reply("Linked.", {"tender_id": "t016", "from_id": "b1", "to_id": "s9"}),
        reply("Linked.", {"tender_id": "t999", "from_id": "b1", "to_id": "s9"}),
    )

    assert ask(client, "Link?")["focus"] == {"tender_id": "t016", "from_id": None, "to_id": None}
    assert ask(client, "Link?")["focus"] is None


def test_a_reply_that_is_not_json_is_the_answer_alone(client: TestClient) -> None:
    client.app.state.complete = FakeModel("Nothing in the sandbox says so.")  # type: ignore[attr-defined]

    assert ask(client, "Who is the mayor?") == {
        "answer": "Nothing in the sandbox says so.",
        "focus": None,
    }


def test_explaining_a_tender_lights_its_strongest_connection(client: TestClient) -> None:
    model = FakeModel("A plain explanation.")
    client.app.state.complete = model  # type: ignore[attr-defined]

    response = client.post("/api/assistant/tenders/t017/explain", json={"language": "mk"})

    assert response.status_code == 200
    assert response.json() == {
        "answer": "A plain explanation.",
        "focus": {"tender_id": "t017", "from_id": "b4", "to_id": "s4"},
    }
    [system, question] = model.sent[0]
    assert "Write the answer in Macedonian" in system["content"]
    assert "СИН-017" in question["content"]


def test_explaining_a_tender_the_sandbox_lacks_is_not_found(client: TestClient) -> None:
    client.app.state.complete = FakeModel()  # type: ignore[attr-defined]

    response = client.post("/api/assistant/tenders/t999/explain", json={})

    assert response.status_code == 404


def test_a_model_that_cannot_answer_is_a_bad_gateway(client: TestClient) -> None:
    def unavailable(messages: list[Message]) -> str:
        raise AssistantUnavailable("busy")

    client.app.state.complete = unavailable  # type: ignore[attr-defined]

    response = client.post(
        "/api/assistant/chat", json={"messages": [{"role": "user", "content": "Hi"}]}
    )

    assert response.status_code == 502


def test_qwen_retries_a_busy_proxy_and_asks_for_room_to_think() -> None:
    requests: list[httpx2.Request] = []

    def proxy(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx2.Response(429, json={"error": "busy"})
        return httpx2.Response(200, json={"choices": [{"message": {"content": "Здраво"}}]})

    qwen = Qwen(
        "https://proxy.test/v1/",
        "key",
        "qwen4-4",
        transport=httpx2.MockTransport(proxy),
        backoff_seconds=0,
    )

    assert qwen([{"role": "user", "content": "Здраво!"}]) == "Здраво"
    assert len(requests) == 2
    assert str(requests[-1].url) == "https://proxy.test/v1/chat/completions"
    assert requests[-1].headers["Authorization"] == "Bearer key"
    body = json.loads(requests[-1].content)
    assert body["model"] == "qwen4-4"
    assert body["max_tokens"] >= 32768


def test_qwen_treats_an_empty_answer_as_unavailable() -> None:
    def proxy(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"choices": [{"message": {"content": ""}}]})

    qwen = Qwen("https://proxy.test/v1", "key", "qwen4-4", transport=httpx2.MockTransport(proxy))

    with pytest.raises(AssistantUnavailable):
        qwen([{"role": "user", "content": "Hi"}])
