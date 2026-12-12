"""Seam 2, Tenders: the detail of one Tender, as the Tender page shows it.

No recorded Contract belongs to a recorded notice, so the tests with Contracts relabel
recorded ones (tests/support/contracts.py: `relabelled`).
"""

import hashlib
import re
from datetime import UTC, datetime

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.contracts import case, relabelled
from tests.support.portal import RECORDING, load_recorded_notices

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
GAS_PIPELINE_DESIGN = "209a17a2-d20b-46d9-a977-769d6c3275a0"  # 21619/2026, undivided
OFFICE_SUPPLIES = "2052b54b-569f-46c5-861b-a46139bfca4f"  # 21300/2026, estimate published
FURNITURE = "f6da7475-ffaa-4ced-8087-be6ca37cb55e"  # A Contract with both its offers known
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
DIGIT_EXPRESS = {
    "id": "6110428",
    "name": "Друштво за производство, трговија и услуги ДИГИТ ЕКСПРЕС ММ ДООЕЛ"
    " експорт-импорт Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
DE_NI_KOMPANI = {
    "id": "4736915",
    "name": "Трговско друштво за производство, услуги и трговија на големо и мало Тони"
    " Златески 93 ДЕ-НИ-КОМПАНИ увоз-извоз Прилеп ДООЕЛ",
    "is_sole_trader": False,
    "is_foreign": False,
}


@pytest.fixture
def recorded_tenders(database: Engine) -> Engine:
    with time_machine.travel(FETCHED_AT, tick=False):
        load_recorded_notices(database)
    return database


@pytest.mark.usefixtures("recorded_tenders")
def test_a_tender_has_its_buyer_procedure_lots_portal_link_and_snapshot(
    signed_in: TestClient,
) -> None:
    response = signed_in.get(f"/api/tenders/{X_RAY_SUPPLIES}")

    assert response.status_code == 200
    tender = response.json()
    for of_contracts in ("bidders", "bidders_exact_per_lot", "awards", "contracts"):
        tender.pop(of_contracts)
    buyer_id = tender["buyer"].pop("id")
    published_at, bid_deadline = tender.pop("published_at"), tender.pop("bid_deadline")
    snapshot = tender.pop("snapshot")
    assert tender == {
        "id": X_RAY_SUPPLIES,
        "notice_number": "21617/2026",
        "subject": "Потрошен материјал за РТГ",
        "buyer": {
            "name": "ЈЗУ Градска општа болница „8-ми Септември“ Скопје",
            "address": "ул.„Бледски договор“ бб Скопје",
            "city": "Скопје",
        },
        "procedure_type": "SimplifiedOpenProcedure",
        "contract_type": "Goods",
        "cpv_codes": ["32354110-3"],
        "estimated_value": None,
        "is_divided": True,
        "has_e_auction": False,
        "is_framework_agreement": True,
        "lots": [
            {"number": 1, "subject": "1 Само-експандирачки васкуларен стент-систем"},
            {
                "number": 2,
                "subject": "2 Систем со одвојливи спирали во варијанти Fibered, Packing и Soft",
            },
            {"number": 3, "subject": "3 Билијарен дренажен катетерски систем"},
            {"number": 4, "subject": "4 Каротиден самоекспандирачки стент"},
            {"number": 5, "subject": "5 Стерилни антени за еднократна употреба"},
        ],
        "portal_url": "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/"
        f"{X_RAY_SUPPLIES}/14",
    }
    assert buyer_id
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 5, 11, 3, 12, 537000, UTC)
    assert datetime.fromisoformat(bid_deadline) == datetime(2026, 12, 21, 8, 0, tzinfo=UTC)
    assert datetime.fromisoformat(snapshot["fetched_at"]) == FETCHED_AT
    recorded = RECORDING.notice("21617/2026").content
    assert snapshot["content_hash"] == hashlib.sha256(recorded).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", snapshot["entry_hash"])


@pytest.mark.usefixtures("recorded_tenders")
def test_a_published_estimate_is_in_denars_without_vat(signed_in: TestClient) -> None:
    tender = signed_in.get(f"/api/tenders/{OFFICE_SUPPLIES}").json()

    assert tender["estimated_value"] == 1_500_000
    assert tender["lots"] == [{"number": 1, "subject": "Канцелариски материјали"}]


@pytest.mark.usefixtures("recorded_tenders")
@pytest.mark.parametrize("tender_id", ["9b2d8e4a-0000-4000-8000-000000000000", "42", "21617-2026"])
def test_an_unknown_tender_is_a_json_404(signed_in: TestClient, tender_id: str) -> None:
    response = signed_in.get(f"/api/tenders/{tender_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "tender_not_found"}


def test_without_a_session_a_tender_is_refused(client: TestClient) -> None:
    assert client.get(f"/api/tenders/{X_RAY_SUPPLIES}").status_code == 401


@pytest.mark.usefixtures("recorded_tenders")
def test_a_tender_without_contracts_has_no_bidders_awards_or_contracts_yet(
    signed_in: TestClient,
) -> None:
    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    assert (tender["bidders"], tender["awards"], tender["contracts"]) == ([], [], [])
    assert tender["bidders_exact_per_lot"] is None


@pytest.mark.usefixtures("recorded_tenders")
def test_a_tender_has_its_bidders_awards_with_known_offers_and_contracts(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))

    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    assert tender["bidders"] == [DIGIT_EXPRESS, DE_NI_KOMPANI]
    assert tender["bidders_exact_per_lot"] is True
    assert tender["awards"] == [
        {
            "lot_number": 1,
            "subject": "Мебел за опремување на занимални",
            "contract_id": FURNITURE,
            "supplier": DIGIT_EXPRESS,
            "number_of_offers": 2,
            "highest_offer": 376991.34,
            "lowest_offer": 238000.0,
            "offers_are_unit_prices": False,
            "offers": [  # Lowest first
                {"supplier": DE_NI_KOMPANI, "price": 238000.0, "source": "other_of_two"},
                {"supplier": DIGIT_EXPRESS, "price": 376991.34, "source": "contract_value"},
            ],
        }
    ]
    [contract] = tender["contracts"]
    published_at = contract.pop("published_at")
    assert contract == {
        "id": FURNITURE,
        "contract_number": "05-358",
        "supplier": DIGIT_EXPRESS,
        "group_members": [],
        "subcontractors": [],
        "lot_numbers": [1],
        "value_with_vat": 444849.78,
        "value_without_vat": 376991.34,
        "signed_on": "2026-11-02",
        "is_framework_agreement": False,
        "portal_url": f"{CONTRACT_PAGE}{FURNITURE}",
    }
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 7, 10, 41, 12, 67000, UTC)


@pytest.mark.usefixtures("recorded_tenders")
def test_a_contract_names_the_suppliers_group_members_and_subcontractors(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(
        database,
        relabelled(case("group-bid-with-a-foreign-bidder"), "21619/2026"),
        relabelled(case("subcontractor"), "21619/2026"),
    )

    tender = signed_in.get(f"/api/tenders/{GAS_PIPELINE_DESIGN}").json()

    members = {
        contract["supplier"]["id"]: (
            [party["id"] for party in contract["group_members"]],
            [party["id"] for party in contract["subcontractors"]],
        )
        for contract in tender["contracts"]
    }
    assert members == {
        "x-080739007": (["6059376", "5838410", "7044097"], []),
        "6737005": ([], ["5994381"]),
    }
    foreign = [bidder["name"] for bidder in tender["bidders"] if bidder["is_foreign"]]
    assert foreign == ["LSG Building Solutions d.o.o.", "STRABAG AG"]


@pytest.mark.usefixtures("recorded_tenders")
def test_a_divided_tenders_bidders_are_not_exact_per_lot(
    database: Engine, signed_in: TestClient
) -> None:
    contracts.load(database, relabelled(case("several-lots"), "21617/2026"))

    tender = signed_in.get(f"/api/tenders/{X_RAY_SUPPLIES}").json()

    assert tender["bidders_exact_per_lot"] is False
    assert len(tender["bidders"]) == 7
    assert [award["lot_number"] for award in tender["awards"]] == [1, 2, 3]
    assert tender["contracts"][0]["lot_numbers"] == [1, 2, 3]


@pytest.mark.usefixtures("recorded_tenders")
def test_offers_that_are_unit_prices_are_flagged(database: Engine, signed_in: TestClient) -> None:
    contracts.load(database, relabelled(case("unit-prices"), "21618/2026"))

    [award] = signed_in.get(f"/api/tenders/{COMPUTERS}").json()["awards"]

    assert (award["highest_offer"], award["offers_are_unit_prices"], award["offers"]) == (
        6.38,
        True,
        [],
    )
