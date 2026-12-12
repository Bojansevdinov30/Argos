"""Browser smoke tests: the Buyer page, on recorded Contract records and Direct Purchases.

Labels come from the message catalogues and values from the fixtures, so rewording a
string doesn't break these tests.
"""

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import Engine

from tests.support import contracts, direct_purchases
from tests.support.browser import MK, assert_accessible, fact, region, sign_in
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices

pytestmark = pytest.mark.browser

DENTAL_CLINIC = (
    "Јавна здравствена установа Универзитетски стоматолошки клинички центар Св. Пантелејмон Скопје"
)
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026, by the hospital
TOZ_MK = "5774969"  # The Supplier of notice 18085/2026, by the post office


@pytest.fixture
def dental_clinic(database: Engine) -> str:
    """The clinic: its Contract for electricity (Open procedure, 8,260,000 with VAT, signed
    on 02.12.2026) and four of its Direct Purchases, of November 2026. Returns its id."""
    contracts.load(database, contracts.case("unit-prices"))
    direct_purchases.load(
        database,
        *direct_purchases.case_pages(
            "buyer-of-a-contract", "services", "same-supplier-first", "same-supplier-again"
        ),
    )
    [(buyer_id,)] = rows(database, "select buyer_id from contract")
    return str(buyer_id)


def test_a_visitor_sees_a_buyers_spending_procedure_types_top_suppliers_and_direct_purchases(
    page: Page, dental_clinic: str
) -> None:
    page.goto(f"/buyers/{dental_clinic}?from=2026-01-01&to=2026-12-31")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(DENTAL_CLINIC)
    expect(fact(page, "buyer.address")).to_have_text("Ул. Majka Tereзa 17, Скопје")
    spending = region(page, "buyer.spending")
    expect(fact(spending, "buyer.spendingTotal")).to_have_text("8.323.436,00 ден.")
    expect(fact(spending, "buyer.contractsSigned")).to_have_text(worth(1, "8.260.000,00 ден."))
    expect(fact(spending, "buyer.directPurchasesMade")).to_have_text(worth(4, "63.436,00 ден."))
    expect(fact(spending, "buyer.callOffs")).to_have_text(worth(0, "0,00 ден."))
    expect(fact(spending, "buyer.frameworkAgreementsSigned")).to_have_text(worth(0, "0,00 ден."))
    expect(spending.get_by_text(MK["buyer.figuresAre"])).to_be_visible()

    [open_procedure] = region(page, "buyer.procedureTypes").get_by_role("listitem").all()
    expect(open_procedure.get_by_role("heading", level=3)).to_have_text(MK["procedureType.Open"])
    expect(fact(open_procedure, "buyer.tendersPublished")).to_have_text("0")

    top_suppliers = region(page, "buyer.topSuppliers").get_by_role("listitem")
    expect(top_suppliers.get_by_role("heading", level=3)).to_have_text(
        [
            "ЕСМ ПРОДАЖБА ДООЕЛ Скопје",
            re.compile("НОА ТУРС"),
            re.compile("ВИК - ДЕНТАЛ"),
            re.compile("ФАРМА ТРЕЈД"),
        ]
    )
    expect(fact(top_suppliers.nth(2), "buyer.supplierSpending")).to_have_text("14.366,00 ден.")
    expect(fact(top_suppliers.nth(2), "buyer.supplierDirectPurchases")).to_have_text("2")

    [year] = region(page, "buyer.directPurchasesByYear").get_by_role("listitem").all()
    expect(year.get_by_role("heading", level=3)).to_have_text("2026")
    expect(fact(year, "contractType.Goods")).to_have_text(worth(3, "20.036,00 ден."))
    expect(fact(year, "contractType.Services")).to_have_text(worth(1, "43.400,00 ден."))


def test_choosing_a_period_shows_the_spending_in_it(page: Page, dental_clinic: str) -> None:
    page.goto(f"/buyers/{dental_clinic}?from=2026-01-01&to=2026-12-31")
    sign_in(page)
    expect(fact(page, "buyer.spendingTotal")).to_have_text("8.323.436,00 ден.")

    page.get_by_label(MK["buyer.periodFrom"], exact=True).fill("2026-11-12")
    page.get_by_label(MK["buyer.periodTo"], exact=True).fill("2026-11-19")
    page.get_by_role("button", name=MK["buyer.periodShow"]).click()

    expect(page).to_have_url(re.compile(r"\?from=2026-11-12&to=2026-11-19$"))
    expect(fact(page, "buyer.spendingTotal")).to_have_text("49.070,00 ден.")
    expect(region(page, "buyer.procedureTypes")).to_contain_text(MK["buyer.noProcedureTypes"])
    expect(
        region(page, "buyer.topSuppliers").get_by_role("listitem").get_by_role("heading")
    ).to_have_text([re.compile("НОА ТУРС"), re.compile("ФАРМА ТРЕЈД")])


def test_a_buyer_only_direct_purchases_name_shows_what_argos_does_not_know(
    page: Page, database: Engine
) -> None:
    direct_purchases.load(database, *direct_purchases.case_pages("earlier-year", "this-year"))
    [(buyer_id,)] = rows(database, "select id from buyer")
    page.goto(f"/buyers/{buyer_id}?from=2027-01-01&to=2027-12-31")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text("ЈП ЕКО СТРУГА")
    expect(fact(page, "buyer.address")).to_have_text(MK["common.notKnown"])
    expect(fact(page, "buyer.category")).to_have_text(MK["common.notKnown"])
    expect(region(page, "buyer.procedureTypes")).to_contain_text(MK["buyer.noProcedureTypes"])
    expect(region(page, "buyer.topSuppliers")).to_contain_text(MK["buyer.noTopSuppliers"])
    expect(
        region(page, "buyer.directPurchasesByYear").get_by_role("listitem").get_by_role("heading")
    ).to_have_text(["2026", "2025"])


def test_a_buyer_has_what_it_bought_under_framework_agreements_and_by_category(
    page: Page, database: Engine
) -> None:
    """The hospital's two Contracts under framework agreements (500,910 and 516,130.90),
    and the deposit insurance fund's Direct Purchase of hotel and catering services."""
    direct_purchases.load(
        database,
        direct_purchases.recorded_page(),
        *direct_purchases.case_pages("call-off-without-its-agreement", "special-services"),
    )
    [(hospital,)] = rows(database, "select distinct buyer_id from call_off")
    [(fund,)] = rows(
        database, "select buyer_id from direct_purchase where service_category is not null"
    )
    page.goto(f"/buyers/{hospital}?from=2026-01-01&to=2026-12-31")
    sign_in(page)

    spending = region(page, "buyer.spending")
    expect(fact(spending, "buyer.callOffs")).to_have_text(worth(2, "1.017.040,90 ден."))
    expect(fact(spending, "buyer.spendingTotal")).to_have_text("1.017.040,90 ден.")
    assert_accessible(page)

    page.goto(f"/buyers/{fund}")

    years = region(page, "buyer.directPurchasesByYear").get_by_role("listitem")
    expect(years).to_have_count(1)
    year = years.first
    expect(year.get_by_role("heading", level=4)).to_have_text(MK["buyer.serviceCategories"])
    expect(fact(year, "contractType.Services")).to_have_text(worth(1, "2.500,00 ден."))
    category = year.get_by_role("term").filter(has_text="Hotel and catering services")
    expect(category.locator("xpath=following-sibling::dd[1]")).to_have_text(
        worth(1, "2.500,00 ден.")
    )


def test_a_tender_page_links_to_its_buyers_page(page: Page, database: Engine) -> None:
    load_recorded_notices(database)
    page.goto(f"/tenders/{COMPUTERS}")
    sign_in(page)

    fact(page, "tender.buyer").get_by_role("link").click()

    expect(page).to_have_url(re.compile(r"/buyers/[^/]+$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "ЈЗУ Градска општа болница „8-ми Септември“ Скопје"
    )
    assert_accessible(page)


def test_a_suppliers_award_links_to_its_buyers_page(page: Page, database: Engine) -> None:
    contracts.load(database, contracts.case("several-lots"), contracts.case("another-spelling"))
    page.goto(f"/suppliers/{TOZ_MK}")
    sign_in(page)

    award = region(page, "supplier.awards", 1).get_by_role("listitem").first
    fact(award, "contract.buyer").get_by_role("link").click()

    expect(page).to_have_url(re.compile(r"/buyers/[^/]+$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "АД за поштенски сообраќај Пошта на Северна Македонија во државна сопственост"
    )


def test_an_unknown_buyer_says_it_was_not_found(page: Page) -> None:
    page.goto("/buyers/b-0000000000000000")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(MK["buyer.notFound"])


def worth(number: int, value: str) -> str:
    """How many, and what they are worth, as the page says it."""
    return MK["buyer.countAndValue"].replace("{{number}}", str(number)).replace("{{value}}", value)
