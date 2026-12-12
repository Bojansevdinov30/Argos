"""Browser smoke tests: the search box in the header, and the results page it leads to.

Labels come from the message catalogues and values from the fixtures, so rewording a
string doesn't break these tests.
"""

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.browser import MK, assert_accessible, region, sign_in
from tests.support.contracts import case
from tests.support.portal import load_recorded_notices

pytestmark = pytest.mark.browser

X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # Notice 21617/2026
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # Notice 21618/2026
TOZ_MK = "5774969"  # Spelled with ДОО in one Contract record and with ДООЕЛ in another
TOZ_MK_NOW = "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје"
TOZ_MK_BEFORE = "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДООЕЛ Скопје"


def search_for(page: Page, query: str) -> None:
    """Type the query into the header's search box and submit it."""
    box = page.get_by_role("search")
    box.get_by_label(MK["search.label"]).fill(query)
    box.get_by_role("button", name=MK["search.submit"]).click()


def test_a_visitor_finds_a_supplier_by_another_spelling_and_opens_its_page(
    page: Page, database: Engine
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))
    page.goto("/")
    sign_in(page)

    search_for(page, "тоз-мк дооел")

    expect(page).to_have_url(re.compile(r"/search\?q="))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        MK["search.resultsFor"].replace("{{query}}", "тоз-мк дооел")
    )
    suppliers = region(page, "search.suppliers")
    expect(suppliers.get_by_role("listitem")).to_have_count(1)
    result = suppliers.get_by_role("listitem").first
    expect(result).to_contain_text(MK["search.alias"].replace("{{alias}}", TOZ_MK_BEFORE))
    expect(result).to_contain_text(MK["search.embs"].replace("{{embs}}", TOZ_MK))
    expect(page.get_by_role("search").get_by_label(MK["search.label"])).to_have_value(
        "тоз-мк дооел"
    )
    assert_accessible(page)

    result.get_by_role("link", name=TOZ_MK_NOW).click()

    expect(page).to_have_url(re.compile(f"/suppliers/{TOZ_MK}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(TOZ_MK_NOW)


def test_a_notice_number_without_its_year_leads_from_one_tender_to_another(
    page: Page, database: Engine
) -> None:
    load_recorded_notices(database)
    page.goto(f"/tenders/{X_RAY_SUPPLIES}")
    sign_in(page)

    search_for(page, "21618")

    tenders = region(page, "search.tenders")
    expect(tenders).to_contain_text(MK["search.noticeNumber"].replace("{{number}}", "21618/2026"))
    tenders.get_by_role("link", name="Информатички системи и компјутерска опрема").click()

    expect(page).to_have_url(re.compile(f"/tenders/{COMPUTERS}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Информатички системи и компјутерска опрема"
    )


def test_a_search_that_finds_nothing_says_so(page: Page, database: Engine) -> None:
    load_recorded_notices(database)
    page.goto("/")
    sign_in(page)

    search_for(page, "Непостоечко име")

    nothing = MK["search.nothingFound"].replace("{{query}}", "Непостоечко име")
    expect(page.get_by_text(nothing)).to_be_visible()
    expect(page.get_by_role("region")).to_have_count(0)


def test_a_too_short_query_asks_for_more(page: Page) -> None:
    page.goto("/search?q=%D0%B0")  # "а"
    sign_in(page)

    expect(page.get_by_text(MK["search.tooShort"].replace("{{min}}", "2"))).to_be_visible()
