"""Seam 2, Suppliers: one Supplier or Bidder, as the Supplier page shows it."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.contracts import case, relabelled
from tests.support.portal import load_recorded_notices

TOZ_MK = "5774969"  # A Bidder in notice 18807/2026, the Supplier in 18085/2026
POST_OFFICE_CONTRACT = "5e26ca48-e2cc-423e-bc43-3d46a6f46e87"
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"


def test_a_supplier_has_its_embs_aliases_details_and_awards(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    response = signed_in.get(f"/api/suppliers/{TOZ_MK}")

    assert response.status_code == 200
    supplier = response.json()
    [award] = supplier.pop("awards")
    for of_risk in ("risk_scores", "indicator_results"):  # test_pair_and_annex_risk.py
        supplier.pop(of_risk)
    assert supplier == {
        "id": TOZ_MK,
        "embs": TOZ_MK,
        "name": "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје",
        "aliases": ["Друштво за внатрешна и надворешна трговија ТОЗ-МК ДООЕЛ Скопје"],
        "edb": "4030003482104",
        "address": "ЉУБО ЗДРАВКОВСКИ - ОРЛОВ 18",
        "city": "СКОПЈЕ - ЦЕНТАР",
        "is_sole_trader": False,
        "is_foreign": False,
        "first_seen": "2026-12-03",
    }
    buyer_id = award["buyer"].pop("id")
    published_at = award.pop("published_at")
    assert award == {
        "contract_id": POST_OFFICE_CONTRACT,
        "notice_number": "18085/2026",
        "tender_id": None,  # Argos doesn't have the notice
        "subject": "1.6.1.Канцелариски материјали",
        "buyer": {
            "name": "АД за поштенски сообраќај Пошта на Северна Македонија во државна сопственост"
        },
        "lots": [{"number": 1, "subject": "1.6.1.Канцелариски материјали"}],
        "signed_on": "2026-11-24",
        "value_with_vat": 2577622.3,
        "value_without_vat": 2202835.0,
        "is_framework_agreement": False,
        "portal_url": f"{CONTRACT_PAGE}{POST_OFFICE_CONTRACT}",
    }
    assert buyer_id
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 7, 8, 47, 28, 960000, UTC)


def test_a_supplier_of_several_lots_has_them_in_one_award(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("several-lots"))

    [award] = signed_in.get("/api/suppliers/6115144").json()["awards"]

    assert award["lots"] == [
        {"number": 1, "subject": "Производи од хартија"},
        {"number": 2, "subject": "Прибор за архивирање"},
        {"number": 3, "subject": "Канцелариски прибор"},
    ]


def test_an_award_links_to_its_tender_once_argos_has_it(
    database: Engine, signed_in: TestClient
) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))

    [award] = signed_in.get("/api/suppliers/6110428").json()["awards"]

    assert award["tender_id"] == COMPUTERS


def test_a_bidder_that_won_nothing_has_no_awards(database: Engine, signed_in: TestClient) -> None:
    contracts.load(database, case("awarded-the-higher-of-two-offers"))

    bidder = signed_in.get("/api/suppliers/4736915").json()

    assert bidder["awards"] == []
    assert bidder["aliases"] == []


def test_a_sole_trader_and_a_foreign_supplier_are_flagged(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, case("sole-trader"), case("group-bid-with-a-foreign-bidder"))

    sole_trader = signed_in.get("/api/suppliers/7075839").json()
    foreign = signed_in.get("/api/suppliers/x-080739007").json()

    assert (sole_trader["is_sole_trader"], sole_trader["is_foreign"]) == (True, False)
    assert (foreign["embs"], foreign["is_foreign"], foreign["name"]) == (
        None,
        True,
        "LSG Building Solutions d.o.o.",
    )


@pytest.mark.parametrize("supplier_id", ["0000000", "x-NOBODY", "%20"])
def test_an_unknown_supplier_is_a_json_404(
    database: Engine, signed_in: TestClient, supplier_id: str
) -> None:
    contracts.load(database, case("sole-trader"))

    response = signed_in.get(f"/api/suppliers/{supplier_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "supplier_not_found"}


def test_without_a_session_a_supplier_is_refused(client: TestClient) -> None:
    assert client.get(f"/api/suppliers/{TOZ_MK}").status_code == 401
