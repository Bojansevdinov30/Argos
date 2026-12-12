"""Browser smoke tests: the Risk Scores and evidence cards of large_annex_increase and
repeated_single_bidder on the Supplier, Buyer and Tender pages.

The page fixture runs axe and the sideways scroll check on the screen each test ends on, at
phone and at desktop size: an evidence card open, except for the Supplier without a Risk
Score, which has none to open. Labels come from the message
catalogues and sentences from the API. The data is made with the test-only stand-ins of
seam 1: `annexing`, `relabelled` and `in_tenders`.
"""

import hashlib
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, expect
from sqlalchemy import Engine

from tests.support import annexes, contracts, records
from tests.support.annexes import annexing
from tests.support.backfill_windows import SIX_WEEKS, fetched_completely
from tests.support.browser import MK, coverage_text, fact, region, score_text, sign_in
from tests.support.contracts import (
    in_tenders,
    made_up_id,
    relabelled,
    undivided_with_one_offer,
    without_a_number,
)
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices
from tests.support.records import changed

pytestmark = pytest.mark.browser

SUPPLIER = "5774969"  # another-spelling's Supplier
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
TWENTY_PERCENT = "ee742ff4-c766-42a3-a998-9eb80cf4519a"  # duration-with-dates: +20%
SECOND = made_up_id(2)  # The copy of another-spelling in 90002/2026: the source
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
ANNEX_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-accp-change-contract/"
PAIR_INDICATOR = "Ист единствен понудувач кај ист договорен орган"


def filled(key: str, **values: str) -> str:
    text = MK[key]
    for name, value in values.items():
        text = text.replace(f"{{{{{name}}}}}", value)
    return text


def open_card(results: Locator, title: str) -> Locator:
    """Open the evidence card with this title in the list of results, and return it."""
    item = results.get_by_role("listitem").filter(has_text=title).first
    item.locator("summary").click()
    return item


def repeated_pair(engine: Engine) -> tuple[Any, Any]:
    """One Buyer and Supplier with single-offer Contracts in three Tenders; the copy that is
    the result's source, and the Buyer's id and name and the Supplier's name."""
    fetched_completely(engine, "contracts", *SIX_WEEKS)
    exchanges = in_tenders(undivided_with_one_offer(), 3)
    records.load(engine, exchanges)
    [names] = rows(
        engine,
        "select distinct b.id, b.name, s.name from contract c join buyer b on b.id = c.buyer_id"
        " join supplier s on s.id = c.supplier_id",
    )
    return exchanges[1], names


def check_pair_card(results: Locator, second: Any, buyer_name: str, supplier_name: str) -> None:
    title = filled(
        "repeatedSingleBidder.title",
        indicator=PAIR_INDICATOR,
        buyer=buyer_name,
        supplier=supplier_name,
    )
    card = open_card(results, title)
    expect(card).to_contain_text(MK["risk.state.triggered"])
    expect(card).to_contain_text("во 3 различни тендери")
    expect(fact(card, "risk.coverageFlag")).to_have_text(MK["risk.hasData"])
    expect(fact(card, "repeatedSingleBidder.singleOfferTenders")).to_have_text("3")
    expect(card.get_by_role("link", name=MK["risk.sourceLink"])).to_have_attribute(
        "href", f"{CONTRACT_PAGE}{SECOND}"
    )
    expect(card.locator("code.hash").first).to_have_text(hashlib.sha256(second.content).hexdigest())


def test_a_supplier_page_shows_its_risk_scores_and_opens_a_pairs_evidence_card(
    page: Page, database: Engine
) -> None:
    second, (_, buyer_name, supplier_name) = repeated_pair(database)
    page.goto(f"/suppliers/{SUPPLIER}")
    sign_in(page)

    scores = region(page, "risk.scores")
    expect(fact(scores, "risk.composite")).to_have_text(f"{score_text(100)}{coverage_text(20)}")
    expect(fact(scores, "schemeFamily.connected_supplier")).to_have_text(
        f"{score_text(100)}{coverage_text(100)}"
    )
    expect(fact(scores, "schemeFamily.procedural_abuse")).to_have_text(
        f"{MK['risk.noData']}{coverage_text(0)}"
    )
    check_pair_card(region(page, "risk.results", 1), second, buyer_name, supplier_name)


def test_a_supplier_that_could_be_a_natural_person_shows_why_it_has_no_risk_score(
    page: Page, database: Engine
) -> None:
    records.load(database, [changed(undivided_with_one_offer(), without_a_number)])
    [(supplier_id,)] = rows(database, "select supplier_id from contract")
    page.goto(f"/suppliers/{supplier_id}")
    sign_in(page)

    scores = region(page, "risk.scores")
    expect(scores).to_contain_text(MK["supplier.noRiskScore"])
    expect(scores.get_by_role("term")).to_have_count(0)
    expect(page.get_by_role("region", name=MK["risk.results"].split("{{")[0])).to_have_count(0)


def test_a_buyer_page_shows_its_risk_scores_and_opens_a_pairs_evidence_card(
    page: Page, database: Engine
) -> None:
    second, (buyer_id, buyer_name, supplier_name) = repeated_pair(database)
    page.goto(f"/buyers/{buyer_id}")
    sign_in(page)

    scores = region(page, "risk.scores")
    expect(fact(scores, "risk.composite")).to_have_text(f"{score_text(100)}{coverage_text(20)}")
    expect(fact(scores, "schemeFamily.connected_supplier")).to_have_text(
        f"{score_text(100)}{coverage_text(100)}"
    )
    check_pair_card(region(page, "risk.results", 1), second, buyer_name, supplier_name)


def test_a_tender_page_shows_the_annex_result_of_its_contract(page: Page, database: Engine) -> None:
    contract = relabelled(contracts.case("sole-trader"), "21618/2026")
    annex = annexing(annexes.case("duration-with-dates"), contract)
    fetched_completely(database, "contracts", *SIX_WEEKS)
    load_recorded_notices(database)
    records.load(database, [contract, annex])
    [(contract_number,)] = rows(database, "select contract_number from contract")
    page.goto(f"/tenders/{COMPUTERS}")
    sign_in(page)

    scores = region(page, "risk.scores")
    expect(fact(scores, "schemeFamily.procedural_abuse")).to_have_text(
        f"{score_text(100)}{coverage_text(100)}"
    )
    pairs = region(page, "tender.pairResults", 1)
    expect(pairs).to_contain_text(MK["tender.pairResultsNote"])
    title = filled(
        "largeAnnexIncrease.title",
        label=contract_number,
        indicator="Големо зголемување на вредноста со анекси",
    )
    card = open_card(region(page, "risk.results", 2), title)
    expect(card).to_contain_text(MK["risk.state.triggered"])
    expect(card).to_contain_text("е за 20,00% повисока, од 708.000,00 на 849.600,00 денари")
    expect(fact(card, "risk.coverageFlag")).to_have_text(MK["risk.hasData"])
    expect(fact(card, "largeAnnexIncrease.increase")).to_have_text("+20,00 %")
    expect(card.get_by_role("link", name=MK["risk.sourceLink"])).to_have_attribute(
        "href", f"{ANNEX_PAGE}{TWENTY_PERCENT}"
    )
    expect(card.locator("code.hash").first).to_have_text(hashlib.sha256(annex.content).hexdigest())
