"""Seam 2, the Institutional sandbox: the synthetic network the people graph draws."""

from fastapi.testclient import TestClient


def test_the_sandbox_serves_the_synthetic_network_with_its_indicators(
    client: TestClient,
) -> None:
    response = client.get("/api/sandbox/network")

    assert response.status_code == 200
    network = response.json()
    assert network["synthetic"] is True
    persons = {person["id"]: person for person in network["persons"]}
    organisations = {o["id"] for o in network["organisations"]}
    for role in network["roles"]:
        assert role["person_id"] in persons
        assert role["organisation_id"] in organisations
    for tie in network["ties"]:
        assert {tie["a"], tie["b"]} <= persons.keys()
        assert tie["weight"] == network["tie_weights"][tie["kind"]]

    [first, *_] = network["indicators"]
    assert (first["buyer_id"], first["supplier_id"]) == ("b1", "s1")  # The planted spouses
    assert first["level"] == "high"
    assert first["paths"][0]["ties"] == ["spouse"]
    assert [persons[p]["name"] for p in first["paths"][0]["persons"]] == [
        "Ана Петровска",
        "Марко Петровски",
    ]
    assert network["namesakes"]


def test_no_person_in_the_sandbox_carries_a_score(client: TestClient) -> None:
    network = client.get("/api/sandbox/network").json()
    for person in network["persons"]:
        assert not {key for key in person if "score" in key or "risk" in key}


def test_each_tender_carries_its_bidders_and_connections(client: TestClient) -> None:
    network = client.get("/api/sandbox/network").json()
    organisations = {o["id"]: o for o in network["organisations"]}
    assert network["tenders"]
    for tender in network["tenders"]:
        assert organisations[tender["buyer_id"]]["kind"] == "buyer"
        assert tender["winner_id"] == tender["bidders"][0]
        parties = {tender["buyer_id"], *tender["bidders"]}
        for connection in tender["connections"]:
            assert {connection["from_id"], connection["to_id"]} <= parties
            assert connection["paths"]
