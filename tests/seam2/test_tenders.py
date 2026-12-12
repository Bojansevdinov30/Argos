"""Seam 2, Tenders: the detail of one Tender, as the Tender page shows it.

No recorded Contract belongs to a recorded notice, so the tests with Contracts relabel
recorded ones (tests/support/contracts.py: `relabelled`), and so do the tests with Annexes,
realization reports and cancellations (`annexing`, `realizing` and `cancelling`).
"""

import hashlib
import re
from datetime import UTC, datetime

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support import annexes, cancellations, contracts, realized_contracts
from tests.support.annexes import annexing
from tests.support.cancellations import cancelling
from tests.support.contracts import case, relabelled
from tests.support.portal import RECORDING, load_recorded_notices
from tests.support.realized_contracts import realizing

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
GAS_PIPELINE_DESIGN = "209a17a2-d20b-46d9-a977-769d6c3275a0"  # 21619/2026, undivided
OFFICE_SUPPLIES = "2052b54b-569f-46c5-861b-a46139bfca4f"  # 21300/2026, estimate published
FURNITURE = "f6da7475-ffaa-4ced-8087-be6ca37cb55e"  # A Contract with both its offers known
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
ANNEX_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-accp-change-contract/"
CANCELLATION_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-cancelation/"
REPORT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-realized-contract/"
STREETS = "2de33e9d-4855-4767-9183-b269c24f6623"  # 16638/2025's second Annex: 19 months
ALARMS = "ee742ff4-c766-42a3-a998-9eb80cf4519a"  # 19893/2025: an Annex with an end date
LAPTOPS = "9a5e6c4a-7c1f-410a-83c9-b51900f36c9a"  # 17174/2026's cancellation
UNFORESEEABLE = (  # Legal ground 3, in the law's words
    "доколку промената е потребна поради околности кои договорниот орган не можел да ги"
    " предвиди и суштински не се менува природата на договорот за јавна набавка или"
    " рамковната спогодба"
)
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
    # tests/seam2/test_tender_risk.py and test_pair_and_annex_risk.py
    for of_risk in ("risk_scores", "indicator_results", "pair_results"):
        tender.pop(of_risk)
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
        "cancelled": None,
        "cancellations": [],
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
        "duration": {"months": 12, "days": 365, "starts_on": "2026-11-02", "ends_on": "2027-11-01"},
        "annexes": [],
        "realization": None,
        "portal_url": f"{CONTRACT_PAGE}{FURNITURE}",
    }
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 7, 10, 41, 12, 67000, UTC)


@pytest.mark.usefixtures("recorded_tenders")
def test_a_contract_has_its_annexes_oldest_first(database: Engine, signed_in: TestClient) -> None:
    furniture = case("awarded-the-higher-of-two-offers")  # 12 months, to 1 November 2027
    contracts.load(database, relabelled(furniture, "21618/2026"))
    annexes.load(
        database,
        annexing(annexes.recorded("16638/2025"), furniture),
        annexing(annexes.case("duration-with-dates"), furniture),
    )

    [contract] = signed_in.get(f"/api/tenders/{COMPUTERS}").json()["contracts"]

    first, second = contract["annexes"]
    assert (first["id"], first["duration"], first["duration_change"]) == (
        ALARMS,
        {"months": 15, "days": None, "starts_on": "2025-12-10", "ends_on": "2027-03-10"},
        {"months": None, "days": -236},  # Ends 236 days before the Contract as signed
    )
    published_at = second.pop("published_at")
    assert second == {
        "id": STREETS,
        "old_value_with_vat": 16737933.02,
        "new_value_with_vat": 17634854.62,
        "value_increase_percent": 5.36,
        "changes_duration": True,
        "duration": {"months": 19, "days": None, "starts_on": None, "ends_on": None},
        "duration_change": {"months": 7, "days": None},
        "legal_grounds": [{"code": 3, "text": UNFORESEEABLE}],
        "reason": "поради објективни причини",
        "portal_url": f"{ANNEX_PAGE}{STREETS}",
    }
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 4, 15, 24, 20, 20000, UTC)


@pytest.mark.usefixtures("recorded_tenders")
def test_a_contract_has_the_latest_report_of_how_far_it_was_realized_and_paid(
    database: Engine, signed_in: TestClient
) -> None:
    furniture = relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026")
    contracts.load(database, furniture)
    realized_contracts.load(
        database,
        realizing(realized_contracts.case("realized-in-full"), furniture),  # 6 December
        realizing(realized_contracts.case("realized-in-part"), furniture),  # 7 December
    )

    [contract] = signed_in.get(f"/api/tenders/{COMPUTERS}").json()["contracts"]

    published_at = contract["realization"].pop("published_at")
    assert contract["realization"] == {
        "extent": "partial",
        "contract_value_with_vat": 84193.0,
        "realized_value_with_vat": 23391.0,
        "paid_value_with_vat": 3621.0,
        "portal_url": f"{REPORT_PAGE}805a6b25-cfa5-44ab-bd22-e88069519359",
    }
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 7, 7, 20, 45, 997000, UTC)


@pytest.mark.usefixtures("recorded_tenders")
def test_a_cancelled_tender_has_its_cancellation_with_its_reason(
    database: Engine, signed_in: TestClient
) -> None:
    laptops, _ = cancellations.recorded_rows()
    cancellations.load(
        database, cancellations.page([cancelling(laptops, RECORDING.notice("21618/2026"))])
    )

    tender = signed_in.get(f"/api/tenders/{COMPUTERS}").json()

    assert tender["cancelled"] == "whole"
    [cancellation] = tender["cancellations"]
    published_at = cancellation.pop("published_at")
    explanation = cancellation.pop("explanation")
    assert cancellation == {
        "id": LAPTOPS,
        "reason_code": 17,
        "reason": "оцени дека тендерската документација содржи битни пропусти или недостатоци",
        "cancels_some_lots": False,
        "portal_url": f"{CANCELLATION_PAGE}{LAPTOPS}",
    }
    assert explanation.startswith("Во согласност со Решението на ДКЖ")
    assert datetime.fromisoformat(published_at) == datetime(2026, 12, 7, 14, 46, 16, 797000, UTC)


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


@pytest.mark.usefixtures("recorded_tenders")
def test_a_tender_cancelled_in_some_lots_is_flagged_as_such(
    database: Engine, signed_in: TestClient
) -> None:
    some_lots = cancelling(cancellations.case("some-lots"), RECORDING.notice("21617/2026"))
    cancellations.load(database, cancellations.page([some_lots]))

    tender = signed_in.get(f"/api/tenders/{X_RAY_SUPPLIES}").json()

    assert tender["cancelled"] == "some_lots"
    assert [c["cancels_some_lots"] for c in tender["cancellations"]] == [True]


@pytest.mark.usefixtures("recorded_tenders")
def test_a_tender_cancelled_as_a_whole_and_in_some_lots_is_flagged_as_cancelled_whole(
    database: Engine, signed_in: TestClient
) -> None:
    """Made-up: both rows pointed at one notice. The whole Tender is cancelled."""
    notice = RECORDING.notice("21617/2026")
    laptops, _ = cancellations.recorded_rows()
    cancellations.load(
        database,
        cancellations.page(
            [cancelling(cancellations.case("some-lots"), notice), cancelling(laptops, notice)]
        ),
    )

    tender = signed_in.get(f"/api/tenders/{X_RAY_SUPPLIES}").json()

    assert tender["cancelled"] == "whole"
    assert len(tender["cancellations"]) == 2
