"""Browser smoke tests: the home page's ranked lists of Tenders, Buyers and Suppliers, each
row linking to its page with its Risk Scores and the Risk Indicators that explain them.

The page fixture runs axe and the sideways scroll check on the screen each test ends on, at
phone and at desktop size. Labels come from the message catalogues. The lists of Tenders,
Buyers and Suppliers are made from recorded records with the stand-ins of seam 1
(`relabelled`, `in_tenders`); the list longer than a page from hand-written results scored
by the pipeline's scorer (tests/support/rankings.py).
"""

import re

import pytest
from playwright.sync_api import Locator, Page, expect
from sqlalchemy import Engine

from tests.support import contracts, records
from tests.support.backfill_windows import SIX_WEEKS, fetched_completely
from tests.support.browser import (
    MK,
    assert_accessible,
    coverage_text,
    fact,
    filled,
    score_text,
    sign_in,
)
from tests.support.contracts import in_tenders, relabelled, undivided_with_one_offer
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices
from tests.support.rankings import add_buyers, add_supplier, pair, score

pytestmark = pytest.mark.browser

X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, Lots 1 to 5
SUPPLIER = "5774969"  # another-spelling's Supplier


def ranking(page: Page, kind: str, score_name: str = MK["risk.composite"]) -> Locator:
    """The ranked list of this kind, by the score with this name."""
    return page.get_by_role("region", name=filled(f"home.heading.{kind}", score=score_name))


def rows_of(ranking: Locator) -> Locator:
    return ranking.get_by_role("list").first.locator(":scope > li")


def test_a_visitor_sees_the_tenders_with_the_highest_risk_scores_and_why(
    page: Page, database: Engine
) -> None:
    load_recorded_notices(database)
    contracts.load(
        database, *(relabelled(record, "21617/2026") for record in contracts.recorded_contracts())
    )
    [(subject,)] = rows(database, "select subject from tender where id = :id", id=X_RAY_SUPPLIES)
    page.goto("/")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(MK["home.title"])
    expect(page.get_by_text(MK["home.note"])).to_be_visible()
    tenders = ranking(page, "tenders")
    expect(rows_of(tenders)).to_have_count(1)
    row = rows_of(tenders).first
    # Lots 1-3 had one offer each, Lots 4 and 5 have no Contract record yet; its Contracts
    # have no data for large_annex_increase, which is not marked and so not shown.
    expect(fact(row, "risk.composite")).to_have_text(f"{score_text(100)}{coverage_text(6)}")
    expect(fact(row, "schemeFamily.procedural_abuse")).to_have_text(
        f"{score_text(100)}{coverage_text(30)}"
    )
    expect(fact(row, "schemeFamily.collusion")).to_have_count(0)
    expect(row.get_by_text(filled("home.marked.lot", triggered=3, withData=3))).to_be_visible()
    expect(row.get_by_text(filled("home.withoutData", noData=2))).to_be_visible()
    expect(row.get_by_text("Големо зголемување на вредноста со анекси")).to_have_count(0)
    expect(row).to_contain_text(filled("home.noticeNumber", number="21617/2026"))
    assert_accessible(page)

    row.get_by_role("link", name=subject).click()

    expect(page).to_have_url(re.compile(f"/tenders/{X_RAY_SUPPLIES}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(subject)


def test_a_visitor_switches_to_the_buyers_and_the_suppliers_and_opens_their_pages(
    page: Page, database: Engine
) -> None:
    fetched_completely(database, "contracts", *SIX_WEEKS)
    records.load(database, in_tenders(undivided_with_one_offer(), 3))
    [(buyer_id, buyer_name, supplier_name)] = rows(
        database,
        "select distinct b.id, b.name, s.name from contract c join buyer b on b.id = c.buyer_id"
        " join supplier s on s.id = c.supplier_id",
    )
    page.goto("/")
    sign_in(page)
    expect(ranking(page, "tenders").get_by_text(MK["home.empty.tenders"])).to_be_visible()

    lists = page.get_by_role("navigation", name=MK["home.listsLabel"])
    lists.get_by_role("link", name=MK["home.list.buyers"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=buyers$"))
    expect(lists.get_by_role("link", name=MK["home.list.buyers"])).to_have_attribute(
        "aria-current", "page"
    )
    buyer = rows_of(ranking(page, "buyers")).first
    expect(
        buyer.get_by_text(filled("home.marked.buyer_supplier_pair", triggered=1, withData=1))
    ).to_be_visible()
    assert_accessible(page)
    buyer.get_by_role("link", name=buyer_name).click()
    expect(page).to_have_url(re.compile(f"/buyers/{re.escape(buyer_id)}$"))

    page.go_back()
    lists.get_by_role("link", name=MK["home.list.suppliers"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=suppliers$"))
    supplier = rows_of(ranking(page, "suppliers")).first
    expect(supplier).to_contain_text(filled("party.embs", embs=SUPPLIER))
    expect(
        supplier.get_by_text(filled("home.marked.buyer_supplier_pair", triggered=1, withData=1))
    ).to_be_visible()
    assert_accessible(page)
    supplier.get_by_role("link", name=supplier_name).click()

    expect(page).to_have_url(re.compile(f"/suppliers/{SUPPLIER}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(supplier_name)


def test_a_visitor_pages_through_a_list_and_ranks_it_by_one_scheme_family(
    page: Page, database: Engine
) -> None:
    buyers = [f"buyer-{number:03}" for number in range(51)]
    add_buyers(database, *buyers)
    add_supplier(database, "1000001")
    score(database, *(pair(buyer, "1000001", "triggered") for buyer in buyers))
    page.goto("/?list=buyers")
    sign_in(page)

    expect(rows_of(ranking(page, "buyers"))).to_have_count(50)
    pages = page.get_by_role("navigation", name=MK["home.pagesLabel"])
    pages.get_by_role("link", name=MK["home.next"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=buyers&page=2$"))
    expect(rows_of(ranking(page, "buyers"))).to_have_count(1)
    expect(rows_of(ranking(page, "buyers")).first).to_contain_text("Buyer buyer-050")
    expect(pages.get_by_role("link", name=MK["home.next"])).to_have_count(0)
    expect(pages.get_by_role("link", name=MK["home.previous"])).to_be_visible()
    assert_accessible(page)

    page.get_by_label(MK["home.sortLabel"]).select_option("collusion")
    page.get_by_role("button", name=MK["home.sortSubmit"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=buyers&sort=collusion$"))
    collusion = ranking(page, "buyers", MK["schemeFamily.collusion"])
    expect(collusion.get_by_text(MK["home.empty.buyers"])).to_be_visible()
    assert_accessible(page)

    page.get_by_label(MK["home.sortLabel"]).select_option("connected_supplier")
    page.get_by_role("button", name=MK["home.sortSubmit"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=buyers&sort=connected_supplier$"))
    connected = ranking(page, "buyers", MK["schemeFamily.connected_supplier"])
    expect(rows_of(connected)).to_have_count(50)
    expect(rows_of(connected).first).to_contain_text("Buyer buyer-000")


def test_a_page_past_the_end_of_a_list_leads_back_to_its_first_page(
    page: Page, database: Engine
) -> None:
    add_buyers(database, "buyer-001")
    add_supplier(database, "1000001")
    score(database, pair("buyer-001", "1000001", "triggered"))
    page.goto("/?list=buyers&page=3")
    sign_in(page)

    buyers = ranking(page, "buyers")
    expect(buyers.get_by_text(MK["home.pastTheEnd"])).to_be_visible()
    expect(buyers.get_by_text(MK["home.empty.buyers"])).to_have_count(0)
    assert_accessible(page)
    buyers.get_by_role("link", name=MK["home.firstPage"]).click()

    expect(page).to_have_url(re.compile(r"/\?list=buyers$"))
    expect(rows_of(ranking(page, "buyers"))).to_have_count(1)
