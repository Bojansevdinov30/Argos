"""Browser smoke tests: the Supplier page, on the recorded Contract records.

Labels come from the message catalogues and values from the fixtures, so rewording a
string doesn't break these tests.
"""

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.browser import MK, assert_accessible, fact, region, sign_in
from tests.support.contracts import case, relabelled
from tests.support.portal import load_recorded_notices

pytestmark = pytest.mark.browser

TOZ_MK = "5774969"  # Spelled with ДОО and with ДООЕЛ; the Supplier of notice 18085/2026
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026


def test_a_visitor_sees_a_suppliers_embs_aliases_and_awards(page: Page, database: Engine) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))
    page.goto(f"/suppliers/{TOZ_MK}")
    sign_in(page)

    expect(page).to_have_url(re.compile(f"/suppliers/{TOZ_MK}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје"
    )
    expect(fact(page, "supplier.embs")).to_have_text(TOZ_MK)
    expect(fact(page, "supplier.edb")).to_have_text("4030003482104")
    expect(fact(page, "supplier.firstSeen").locator("time")).to_have_attribute(
        "datetime", "2026-12-03"
    )
    expect(region(page, "supplier.aliases").get_by_role("listitem")).to_have_text(
        ["Друштво за внатрешна и надворешна трговија ТОЗ-МК ДООЕЛ Скопје"]
    )

    award = region(page, "supplier.awards", 1).get_by_role("listitem").first
    expect(award.get_by_role("heading", level=3)).to_have_text("1.6.1.Канцелариски материјали")
    expect(fact(award, "contract.noticeNumber")).to_have_text("18085/2026")
    expect(fact(award, "contract.buyer")).to_have_text(
        "АД за поштенски сообраќај Пошта на Северна Македонија во државна сопственост"
    )
    expect(fact(award, "contract.valueWithoutVat")).to_have_text("2.202.835,00 ден.")
    expect(fact(award, "contract.signedOn")).to_have_text("24 ноември 2026")


def test_an_award_links_to_its_tender_page(page: Page, database: Engine) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))
    page.goto("/suppliers/6110428")
    sign_in(page)

    award = region(page, "supplier.awards", 1).get_by_role("listitem").first
    award.get_by_role("link", name="Мебел за опремување на занимални").click()

    expect(page).to_have_url(re.compile(f"/tenders/{COMPUTERS}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Информатички системи и компјутерска опрема"
    )


def test_a_foreign_supplier_and_a_sole_trader_are_marked(page: Page, database: Engine) -> None:
    contracts.load(database, case("group-bid-with-a-foreign-bidder"), case("sole-trader"))
    page.goto("/suppliers/x-080739007")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text("LSG Building Solutions d.o.o.")
    expect(page.locator(".marks")).to_have_text(MK["party.foreign"])
    expect(fact(page, "supplier.embs")).to_have_text(MK["supplier.noEmbs"])
    assert_accessible(page)

    page.goto("/suppliers/7075839")

    expect(page.locator(".marks")).to_have_text(MK["party.soleTrader"])
    expect(region(page, "supplier.aliases")).to_contain_text(MK["supplier.noAliases"])


def test_an_unknown_supplier_says_it_was_not_found(page: Page) -> None:
    page.goto("/suppliers/0000000")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(MK["supplier.notFound"])
