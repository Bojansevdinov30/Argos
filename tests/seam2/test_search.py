"""Seam 2, search: one query finds Tenders by notice number, Buyers by name and Suppliers by
name, by any spelling of their name, or by ЕМБС, as the search page shows them."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.contracts import case
from tests.support.portal import load_recorded_notices

COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026
CITY_HOSPITAL = "ЈЗУ Градска општа болница „8-ми Септември“ Скопје"  # Its Buyer
TOZ_MK = "5774969"  # Spelled with ДОО in one Contract record and with ДООЕЛ in another
TOZ_MK_NOW = "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје"  # The latest
TOZ_MK_BEFORE = "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДООЕЛ Скопје"
NOTHING = {"results": [], "has_more": False}


def test_a_tender_is_found_by_its_notice_number(database: Engine, signed_in: TestClient) -> None:
    load_recorded_notices(database)

    response = signed_in.get("/api/search", params={"q": "21618/2026"})

    assert response.status_code == 200
    [tender] = response.json()["tenders"]["results"]
    buyer_id = tender["buyer"].pop("id")
    assert tender == {
        "id": COMPUTERS,
        "notice_number": "21618/2026",
        "subject": "Информатички системи и компјутерска опрема",
        "buyer": {"name": CITY_HOSPITAL},
    }
    assert buyer_id


def test_a_notice_number_without_its_year_finds_that_number_of_any_year(
    database: Engine, signed_in: TestClient
) -> None:
    load_recorded_notices(database)

    by_number = signed_in.get("/api/search", params={"q": "21618"}).json()
    by_part_of_a_number = signed_in.get("/api/search", params={"q": "2161"}).json()

    assert notice_numbers(by_number) == ["21618/2026"]
    assert notice_numbers(by_part_of_a_number) == []  # Not 21617/2026 to 21619/2026


def notice_numbers(found: dict[str, Any]) -> list[str]:
    return [tender["notice_number"] for tender in found["tenders"]["results"]]


def test_a_buyer_is_found_by_its_name_in_any_case(database: Engine, signed_in: TestClient) -> None:
    load_recorded_notices(database)

    lower = signed_in.get("/api/search", params={"q": "градска општа болница"}).json()
    upper = signed_in.get("/api/search", params={"q": "ГРАДСКА ОПШТА"}).json()
    spaced = signed_in.get("/api/search", params={"q": " градска   општа\tболница "}).json()

    assert upper["buyers"] == spaced["buyers"] == lower["buyers"]
    [buyer] = lower["buyers"]["results"]
    assert buyer.pop("id")
    assert buyer == {"name": CITY_HOSPITAL, "city": "Скопје"}
    assert lower["tenders"]["results"] == []  # A name finds no notice number


def test_a_cyrillic_query_finds_a_name_spelled_with_latin_look_alikes(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("subcontractor"))  # Its Buyer's ООУ begins with a Latin O

    found = signed_in.get("/api/search", params={"q": "ООУ„Дане Крапчев“"}).json()

    [school] = found["buyers"]["results"]
    assert school["name"] == "OОУ„Дане Крапчев“ - Скопје"
    assert school["name"][0] == "O"  # Latin


def test_a_supplier_is_found_by_another_spelling_of_its_name(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    by_alias = signed_in.get("/api/search", params={"q": "тоз-мк дооел"}).json()
    by_name = signed_in.get("/api/search", params={"q": "ТОЗ-МК ДОО Скопје"}).json()

    assert by_alias["suppliers"]["results"] == [
        {
            "id": TOZ_MK,
            "embs": TOZ_MK,
            "name": TOZ_MK_NOW,
            "matched_alias": TOZ_MK_BEFORE,  # What the query found, when not the latest name
            "city": "СКОПЈЕ - ЦЕНТАР",
            "is_sole_trader": False,
            "is_foreign": False,
        }
    ]
    [found] = by_name["suppliers"]["results"]
    assert (found["id"], found["matched_alias"]) == (TOZ_MK, None)


def test_a_supplier_is_found_by_its_embs(database: Engine, signed_in: TestClient) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    found = signed_in.get("/api/search", params={"q": TOZ_MK}).json()

    [supplier] = found["suppliers"]["results"]
    assert (supplier["id"], supplier["embs"], supplier["name"]) == (TOZ_MK, TOZ_MK, TOZ_MK_NOW)
    assert supplier["matched_alias"] is None
    assert found["tenders"]["results"] == found["buyers"]["results"] == []


def test_a_foreign_bidder_without_an_embs_is_found_by_its_name_in_any_case(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("group-bid-with-a-foreign-bidder"))

    [found] = signed_in.get("/api/search", params={"q": "strabag"}).json()["suppliers"]["results"]

    assert (found["id"], found["embs"], found["name"], found["is_foreign"]) == (
        "x-FN61689W",
        None,
        "STRABAG AG",
        True,
    )


@pytest.mark.parametrize("params", [{}, {"q": ""}, {"q": "   "}, {"q": "А"}, {"q": " 1 "}])
def test_an_empty_or_too_short_query_finds_nothing_and_says_why(
    database: Engine, signed_in: TestClient, params: dict[str, str]
) -> None:
    load_recorded_notices(database)
    contracts.load(database, case("several-lots"))

    response = signed_in.get("/api/search", params=params)

    assert response.status_code == 200
    assert response.json() == {
        "too_short": True,
        "min_length": 2,
        "tenders": NOTHING,
        "buyers": NOTHING,
        "suppliers": NOTHING,
    }


def test_a_query_that_matches_nothing_finds_nothing(
    database: Engine, signed_in: TestClient
) -> None:
    load_recorded_notices(database)
    contracts.load(database, case("several-lots"), case("another-spelling"))

    found = signed_in.get("/api/search", params={"q": "Непостоечко име"}).json()

    assert found == {
        "too_short": False,
        "min_length": 2,
        "tenders": NOTHING,
        "buyers": NOTHING,
        "suppliers": NOTHING,
    }


def test_lower_case_cyrillic_finds_upper_case_names_twenty_at_a_time(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, *contracts.every_contract())  # More than 20 names with ДООЕЛ

    found = signed_in.get("/api/search", params={"q": "дооел"}).json()["suppliers"]

    assert len(found["results"]) == 20
    assert found["has_more"] is True
    for supplier in found["results"]:
        assert "ДООЕЛ" in (supplier["matched_alias"] or supplier["name"])


@pytest.mark.parametrize("wildcards", ["%%", "__", "%_"])
def test_like_wildcards_in_a_query_match_only_themselves(
    database: Engine, signed_in: TestClient, wildcards: str
) -> None:
    load_recorded_notices(database)
    contracts.load(database, case("several-lots"))

    found = signed_in.get("/api/search", params={"q": wildcards}).json()

    assert (found["tenders"], found["buyers"], found["suppliers"]) == (NOTHING, NOTHING, NOTHING)


def test_without_a_session_search_is_refused(client: TestClient) -> None:
    assert client.get("/api/search", params={"q": TOZ_MK}).status_code == 401
