"""Seam 2, Buyers: one Buyer's spending in a period, as the Buyer page shows it.

Spending is the value with VAT of the Contracts the Buyer signed in the period, of the
Contracts it concluded under framework agreements in it and of the Direct Purchases it made
in it: the Direct Purchases list gives no value without VAT. Framework agreements are
counted apart, at their ceilings, which are not spending. Expected values are read off the
recorded fixtures by hand.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from pipeline.reading import PORTAL_TIME_ZONE
from tests.support import contracts, direct_purchases
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices

DENTAL_CLINIC = (
    "Јавна здравствена установа Универзитетски стоматолошки клинички центар Св. Пантелејмон Скопје"
)
PUBLIC_INTEREST = (
    "Правни лица основани за задоволување на потребите од јавен интерес – Член 9 став 1"
    " алинеја б) од Законот"
)
ESM = {
    "id": "6548474",
    "name": "ЕСМ ПРОДАЖБА ДООЕЛ Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
NOA_TOURS = {
    "id": "6860222",
    "name": "Друштво за туризам, трговија и услуги НОА ТУРС ДООЕЛ Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
VIK_DENTAL = {
    "id": "6417078",
    "name": "Друштво за производство, промет, трговија и услуги ВИК - ДЕНТАЛ ДОО увоз-извоз Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
FARMA_TREJD = {
    "id": "5389917",
    "name": "Друштво за производство, трговија и услуги ФАРМА ТРЕЈД ДООЕЛ увоз-извоз Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
PARACELSUS = {
    "id": "6473415",
    "name": "Друштво за трговија и услуги ПАРАЦЕЛЗУС ДООЕЛ Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
BIOTEK = {
    "id": "5283965",
    "name": "Друштво за промет и услуги БИОТЕК ДОО експорт-импорт Скопје",
    "is_sole_trader": False,
    "is_foreign": False,
}
NONE = {"count": 0, "value_with_vat": 0.0}
THE_CLINICS_DIRECT_PURCHASES = (
    "buyer-of-a-contract",  # Goods, 5,670 on 19.11.2026, from ФАРМА ТРЕЈД
    "services",  # Services, 43,400 on 12.11.2026, from НОА ТУРС
    "same-supplier-first",  # Goods, 2,016 on 04.11.2026, from ВИК - ДЕНТАЛ
    "same-supplier-again",  # Goods, 12,350 on 23.11.2026, from ВИК - ДЕНТАЛ
)


@pytest.fixture
def dental_clinic(database: Engine) -> str:
    """The clinic: its Contract for electricity (Open procedure, 8,260,000 with VAT, signed
    on 02.12.2026) and four of its Direct Purchases. Returns its id."""
    contracts.load(database, contracts.case("unit-prices"))
    direct_purchases.load(database, *direct_purchases.case_pages(*THE_CLINICS_DIRECT_PURCHASES))
    [(buyer_id,)] = rows(database, "select buyer_id from contract")
    return str(buyer_id)


def test_a_buyer_has_its_spending_procedure_types_top_suppliers_and_direct_purchases(
    signed_in: TestClient, dental_clinic: str
) -> None:
    response = signed_in.get(f"/api/buyers/{dental_clinic}?from=2026-01-01&to=2026-12-31")

    assert response.status_code == 200
    buyer = response.json()
    for of_risk in ("risk_scores", "indicator_results"):  # test_pair_and_annex_risk.py
        buyer.pop(of_risk)
    assert buyer == {
        "id": dental_clinic,
        "name": DENTAL_CLINIC,
        "address": "Ул. Majka Tereзa 17",
        "city": "Скопје",
        "category": PUBLIC_INTEREST,
        "period": {"from": "2026-01-01", "to": "2026-12-31"},
        "spending": {
            "value_with_vat": 8323436.0,
            "contracts": {"count": 1, "value_with_vat": 8260000.0},
            "call_offs": NONE,
            "direct_purchases": {"count": 4, "value_with_vat": 63436.0},
            "framework_agreements": NONE,
        },
        "procedure_types": [
            {
                "procedure_type": "Open",
                "tenders": 0,
                "contracts": {"count": 1, "value_with_vat": 8260000.0},
            }
        ],
        "top_suppliers": [
            {
                "supplier": ESM,
                "value_with_vat": 8260000.0,
                "contracts": 1,
                "call_offs": 0,
                "direct_purchases": 0,
            },
            {
                "supplier": NOA_TOURS,
                "value_with_vat": 43400.0,
                "contracts": 0,
                "call_offs": 0,
                "direct_purchases": 1,
            },
            {
                "supplier": VIK_DENTAL,
                "value_with_vat": 14366.0,
                "contracts": 0,
                "call_offs": 0,
                "direct_purchases": 2,
            },
            {
                "supplier": FARMA_TREJD,
                "value_with_vat": 5670.0,
                "contracts": 0,
                "call_offs": 0,
                "direct_purchases": 1,
            },
        ],
        "direct_purchases_by_year": [
            {
                "year": 2026,
                "count": 4,
                "value_with_vat": 63436.0,
                "contract_types": [
                    {"contract_type": "Goods", "count": 3, "value_with_vat": 20036.0},
                    {"contract_type": "Services", "count": 1, "value_with_vat": 43400.0},
                ],
                "service_categories": [],
            }
        ],
    }


def test_only_what_was_signed_or_bought_in_the_period_counts_both_days_included(
    signed_in: TestClient, dental_clinic: str
) -> None:
    buyer = signed_in.get(f"/api/buyers/{dental_clinic}?from=2026-11-12&to=2026-11-19").json()

    assert buyer["period"] == {"from": "2026-11-12", "to": "2026-11-19"}
    assert buyer["spending"] == {
        "value_with_vat": 49070.0,
        "contracts": NONE,
        "call_offs": NONE,
        "direct_purchases": {"count": 2, "value_with_vat": 49070.0},
        "framework_agreements": NONE,
    }
    assert buyer["procedure_types"] == []
    assert [(top["supplier"]["id"], top["value_with_vat"]) for top in buyer["top_suppliers"]] == [
        (NOA_TOURS["id"], 43400.0),
        (FARMA_TREJD["id"], 5670.0),
    ]
    assert [  # Every year, whatever the period
        (year["year"], year["count"]) for year in buyer["direct_purchases_by_year"]
    ] == [(2026, 4)]


def test_a_buyer_only_direct_purchases_name_has_them_summed_for_every_year(
    database: Engine, signed_in: TestClient
) -> None:
    direct_purchases.load(
        database,
        *direct_purchases.case_pages("earlier-year", "earlier-year-services", "this-year"),
    )
    [(buyer_id,)] = rows(database, "select id from buyer")

    buyer = signed_in.get(f"/api/buyers/{buyer_id}?from=2026-01-01&to=2026-12-31").json()

    assert {key: buyer[key] for key in ("name", "address", "city", "category")} == {
        "name": "ЈП ЕКО СТРУГА",
        "address": None,
        "city": None,
        "category": None,
    }
    assert buyer["spending"]["direct_purchases"] == {"count": 1, "value_with_vat": 16575.0}
    assert buyer["direct_purchases_by_year"] == [
        {
            "year": 2026,
            "count": 1,
            "value_with_vat": 16575.0,
            "contract_types": [{"contract_type": "Goods", "count": 1, "value_with_vat": 16575.0}],
            "service_categories": [],
        },
        {
            "year": 2025,
            "count": 2,
            "value_with_vat": 16978.0,
            "contract_types": [
                {"contract_type": "Goods", "count": 1, "value_with_vat": 2260.0},
                {"contract_type": "Services", "count": 1, "value_with_vat": 14718.0},
            ],
            "service_categories": [],
        },
    ]


def test_a_direct_purchase_without_a_supplier_is_spending_with_no_top_supplier(
    database: Engine, signed_in: TestClient
) -> None:
    direct_purchases.load(database, *direct_purchases.case_pages("special-services", "no-embs"))
    [(buyer_id,)] = rows(database, "select id from buyer")

    buyer = signed_in.get(f"/api/buyers/{buyer_id}?from=2026-01-01&to=2026-12-31").json()

    assert buyer["spending"]["direct_purchases"] == {"count": 2, "value_with_vat": 6755.0}
    assert [
        (top["supplier"]["id"], top["value_with_vat"], top["direct_purchases"])
        for top in buyer["top_suppliers"]
    ] == [("6247032", 2500.0, 1)]


def test_direct_purchases_of_special_services_are_also_summed_by_their_category(
    database: Engine, signed_in: TestClient
) -> None:
    """Of the deposit insurance fund's two Direct Purchases of services in 2026, one names
    its category of special services; the other, insurance, names none."""
    direct_purchases.load(database, *direct_purchases.case_pages("special-services", "no-embs"))
    [(buyer_id,)] = rows(database, "select id from buyer")

    buyer = signed_in.get(f"/api/buyers/{buyer_id}").json()

    assert buyer["direct_purchases_by_year"] == [
        {
            "year": 2026,
            "count": 2,
            "value_with_vat": 6755.0,
            "contract_types": [{"contract_type": "Services", "count": 2, "value_with_vat": 6755.0}],
            "service_categories": [
                {
                    "service_category": "Hotel and catering services",
                    "count": 1,
                    "value_with_vat": 2500.0,
                }
            ],
        }
    ]


def test_the_top_suppliers_are_the_ten_with_the_most_spending(
    database: Engine, signed_in: TestClient
) -> None:
    eleven_suppliers: list[dict[str, Any]] = [
        {
            **direct_purchases.case("services"),
            "Id": str(UUID(int=number)),
            "VendorMB": f"10000{number:02}",
            "ContractPrice": 1000.0 * number,
        }
        for number in range(1, 12)
    ]
    direct_purchases.load(database, direct_purchases.page(eleven_suppliers))
    [(buyer_id,)] = rows(database, "select id from buyer")

    buyer = signed_in.get(f"/api/buyers/{buyer_id}?from=2026-01-01&to=2026-12-31").json()

    assert [top["supplier"]["id"] for top in buyer["top_suppliers"]] == [
        f"10000{number:02}" for number in range(11, 1, -1)
    ]


@pytest.fixture
def hospital(database: Engine) -> str:
    """The hospital: it published notices 21618/2026 and 21617/2026 (Simplified open
    procedure) on 05.12.2026, signed the framework agreement of 14171/2026 (1,179,882 with
    VAT) on 15.09.2026, and concluded Contracts under framework agreements: 500,910 from
    ПАРАЦЕЛЗУС on 24.11.2026 under that one, and 516,130.90 from БИОТЕК on 16.11.2026
    under 16273/2026. Returns its id."""
    load_recorded_notices(database)
    direct_purchases.load(
        database,
        direct_purchases.recorded_page(),
        direct_purchases.recorded_framework_agreement(),
        *direct_purchases.case_pages("call-off-without-its-agreement"),
    )
    return _buyer_of(database, "21617/2026")


def test_a_framework_agreement_is_counted_apart_and_what_was_bought_under_it_is_spending(
    signed_in: TestClient, hospital: str
) -> None:
    buyer = signed_in.get(f"/api/buyers/{hospital}?from=2026-01-01&to=2026-12-31").json()

    assert buyer["spending"] == {
        "value_with_vat": 1017040.9,
        "contracts": NONE,
        "call_offs": {"count": 2, "value_with_vat": 1017040.9},
        "direct_purchases": NONE,
        "framework_agreements": {"count": 1, "value_with_vat": 1179882.0},
    }
    assert buyer["procedure_types"] == [
        {"procedure_type": "SimplifiedOpenProcedure", "tenders": 2, "contracts": NONE}
    ]
    assert buyer["top_suppliers"] == [
        {
            "supplier": BIOTEK,
            "value_with_vat": 516130.9,
            "contracts": 0,
            "call_offs": 1,
            "direct_purchases": 0,
        },
        {
            "supplier": PARACELSUS,
            "value_with_vat": 500910.0,
            "contracts": 0,
            "call_offs": 1,
            "direct_purchases": 0,
        },
    ]
    assert buyer["direct_purchases_by_year"] == []


def test_a_contract_under_a_framework_agreement_counts_on_the_day_it_was_concluded(
    signed_in: TestClient, hospital: str
) -> None:
    buyer = signed_in.get(f"/api/buyers/{hospital}?from=2026-11-17&to=2026-11-24").json()

    assert buyer["spending"]["call_offs"] == {"count": 1, "value_with_vat": 500910.0}
    assert buyer["spending"]["framework_agreements"] == NONE
    assert [top["supplier"]["id"] for top in buyer["top_suppliers"]] == [PARACELSUS["id"]]


@pytest.mark.parametrize(
    ("first_day", "last_day", "tenders"),
    [
        ("2026-12-05", "2026-12-05", [2]),
        ("2026-12-06", "2026-12-31", []),
        ("2026-11-01", "2026-12-04", []),
    ],
)
def test_tenders_count_in_the_period_they_were_published_in(
    database: Engine, signed_in: TestClient, first_day: str, last_day: str, tenders: list[int]
) -> None:
    load_recorded_notices(database)
    hospital = _buyer_of(database, "21617/2026")

    buyer = signed_in.get(f"/api/buyers/{hospital}?from={first_day}&to={last_day}").json()

    assert [share["tenders"] for share in buyer["procedure_types"]] == tenders


@pytest.mark.parametrize(
    ("query", "period"),
    [
        ("to=2026-11-30", {"from": "2025-12-01", "to": "2026-11-30"}),
        ("to=2028-02-29", {"from": "2027-03-01", "to": "2028-02-29"}),
        ("from=2026-11-30&to=2026-11-30", {"from": "2026-11-30", "to": "2026-11-30"}),
    ],
)
def test_a_period_starts_a_year_before_it_ends_unless_chosen(
    signed_in: TestClient, dental_clinic: str, query: str, period: dict[str, str]
) -> None:
    assert signed_in.get(f"/api/buyers/{dental_clinic}?{query}").json()["period"] == period


def test_without_an_end_a_period_ends_today_in_skopje(
    signed_in: TestClient, dental_clinic: str
) -> None:
    today = datetime.now(PORTAL_TIME_ZONE).date().isoformat()

    period = signed_in.get(f"/api/buyers/{dental_clinic}").json()["period"]

    assert period == signed_in.get(f"/api/buyers/{dental_clinic}?to={today}").json()["period"]
    assert period["to"] == today


@pytest.mark.parametrize(
    "query", ["from=2026-12-02&to=2026-12-01", "from=yesterday", "to=2026-13-01"]
)
def test_a_period_that_is_no_period_is_refused(
    signed_in: TestClient, dental_clinic: str, query: str
) -> None:
    assert signed_in.get(f"/api/buyers/{dental_clinic}?{query}").status_code == 422


@pytest.mark.parametrize("buyer_id", ["b-0000000000000000", "x-NOBODY", "%20"])
def test_an_unknown_buyer_is_a_json_404(
    signed_in: TestClient, dental_clinic: str, buyer_id: str
) -> None:
    response = signed_in.get(f"/api/buyers/{buyer_id}")

    assert response.status_code == 404
    assert response.json() == {"detail": "buyer_not_found"}


def test_without_a_session_a_buyer_is_refused(client: TestClient, dental_clinic: str) -> None:
    assert client.get(f"/api/buyers/{dental_clinic}").status_code == 401


def _buyer_of(database: Engine, notice_number: str) -> str:
    """The id of the Buyer of the Tender with this notice number."""
    [(buyer_id,)] = rows(
        database,
        "select buyer_id from tender where notice_number = :notice_number",
        notice_number=notice_number,
    )
    return str(buyer_id)
