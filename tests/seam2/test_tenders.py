"""Seam 2, Tenders: the detail of one Tender, as the Tender page shows it."""

import hashlib
import re
from datetime import UTC, datetime

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.support.portal import RECORDING, load_recorded_notices

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided
OFFICE_SUPPLIES = "2052b54b-569f-46c5-861b-a46139bfca4f"  # 21300/2026, estimate published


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
