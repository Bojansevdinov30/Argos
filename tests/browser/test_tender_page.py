"""Browser smoke tests: the Tender page, on the recorded fixtures.

Labels come from the message catalogues and values from the fixtures, so rewording a
string doesn't break these tests. No recorded Contract belongs to a recorded notice, so
the tests with Contracts relabel recorded ones (tests/support/contracts.py: `relabelled`).
"""

import hashlib
import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.browser import MK, assert_accessible, fact, region, sign_in
from tests.support.contracts import case, relabelled
from tests.support.portal import RECORDING, load_recorded_notices

pytestmark = pytest.mark.browser

X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided into 5 Lots
OFFICE_SUPPLIES = "2052b54b-569f-46c5-861b-a46139bfca4f"  # 21300/2026, estimate published
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
GAS_PIPELINE_DESIGN = "209a17a2-d20b-46d9-a977-769d6c3275a0"  # 21619/2026, undivided
DIGIT_EXPRESS = (
    "Друштво за производство, трговија и услуги ДИГИТ ЕКСПРЕС ММ ДООЕЛ експорт-импорт Скопје"
)


@pytest.fixture
def recorded_tenders(database: Engine) -> None:
    load_recorded_notices(database)


@pytest.mark.usefixtures("recorded_tenders")
def test_a_visitor_opens_a_tender_and_sees_its_facts_lots_and_source(page: Page) -> None:
    page.goto(f"/tenders/{X_RAY_SUPPLIES}")
    sign_in(page)

    expect(page).to_have_url(re.compile(f"/tenders/{X_RAY_SUPPLIES}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text("Потрошен материјал за РТГ")
    expect(fact(page, "tender.noticeNumber")).to_have_text("21617/2026")
    expect(fact(page, "tender.buyer")).to_contain_text(
        "ЈЗУ Градска општа болница „8-ми Септември“ Скопје"
    )
    expect(fact(page, "tender.procedureType")).to_have_text(
        MK["procedureType.SimplifiedOpenProcedure"]
    )
    expect(fact(page, "tender.cpvCodes")).to_have_text("32354110-3")
    expect(fact(page, "tender.estimatedValue")).to_have_text(MK["tender.estimateNotPublished"])
    expect(fact(page, "tender.publishedAt").locator("time")).to_have_attribute(
        "datetime", re.compile(r"^2026-12-05T11:03:12\.537")
    )
    expect(fact(page, "tender.bidDeadline").locator("time")).to_have_attribute(
        "datetime", re.compile(r"^2026-12-21T08:00")
    )

    lots = page.get_by_role("region", name=MK["tender.lots"].replace("{{total}}", "5"))
    expect(lots.get_by_role("listitem")).to_have_count(5)
    expect(lots.get_by_role("listitem").first).to_contain_text(
        "Само-експандирачки васкуларен стент-систем"
    )

    expect(page.get_by_role("link", name=MK["tender.portalLink"])).to_have_attribute(
        "href",
        f"https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/{X_RAY_SUPPLIES}/14",
    )
    expect(fact(page, "tender.snapshotFetched").locator("time")).to_have_attribute(
        "datetime", re.compile(r"^\d{4}-\d{2}-\d{2}T")
    )
    recorded = RECORDING.notice("21617/2026").content
    expect(fact(page, "tender.snapshotHash")).to_have_text(hashlib.sha256(recorded).hexdigest())

    expect(region(page, "tender.contracts", 0)).to_contain_text(MK["tender.noContracts"])


@pytest.mark.usefixtures("recorded_tenders")
def test_a_published_estimate_is_shown_in_denars(page: Page) -> None:
    page.goto(f"/tenders/{OFFICE_SUPPLIES}")
    sign_in(page)

    expect(fact(page, "tender.estimatedValue")).to_contain_text(re.compile(r"1\.500\.000"))
    expect(page.get_by_role("listitem")).to_have_text([re.compile("Канцелариски материјали")])


def test_a_visitor_sees_a_tenders_bidders_awards_and_contracts_and_opens_the_supplier(
    page: Page, database: Engine
) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))
    page.goto(f"/tenders/{COMPUTERS}")
    sign_in(page)

    bidders = region(page, "tender.bidders", 2)
    expect(bidders.get_by_role("link")).to_have_text(
        [DIGIT_EXPRESS, re.compile("ДЕ-НИ-КОМПАНИ увоз-извоз Прилеп ДООЕЛ$")]
    )
    expect(bidders).not_to_contain_text(MK["tender.biddersNotPerLot"])

    award = region(page, "tender.awards", 1).get_by_role("listitem").first
    expect(award.get_by_role("heading", level=3)).to_have_text(
        "Дел 1: Мебел за опремување на занимални"
    )
    expect(fact(award, "tender.supplier")).to_have_text(DIGIT_EXPRESS)
    expect(fact(award, "tender.numberOfOffers")).to_have_text("2")
    expect(fact(award, "tender.highestOffer")).to_have_text("376.991,34 ден.")
    expect(fact(award, "tender.lowestOffer")).to_have_text("238.000,00 ден.")
    known = award.locator(".offers__offer")
    expect(known).to_have_count(2)
    expect(known.first).to_contain_text("238.000,00 ден.")
    expect(known.first).to_contain_text(MK["offerSource.other_of_two"])
    expect(known.last).to_contain_text(MK["offerSource.contract_value"])

    contract = region(page, "tender.contracts", 1).get_by_role("listitem").first
    expect(contract.get_by_role("heading", level=3)).to_have_text(
        MK["contract.title"].replace("{{number}}", "05-358")
    )
    expect(fact(contract, "contract.valueWithoutVat")).to_have_text("376.991,34 ден.")
    expect(fact(contract, "contract.valueWithVat")).to_have_text("444.849,78 ден.")
    expect(fact(contract, "contract.signedOn").locator("time")).to_have_attribute(
        "datetime", "2026-11-02"
    )
    expect(fact(contract, "contract.signedOn")).to_have_text("2 ноември 2026")
    expect(contract.get_by_role("link", name=MK["contract.portalLink"])).to_have_attribute(
        "href",
        "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
        "f6da7475-ffaa-4ced-8087-be6ca37cb55e",
    )
    assert_accessible(page)

    fact(contract, "contract.supplier").get_by_role("link").click()

    expect(page).to_have_url(re.compile("/suppliers/6110428$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(DIGIT_EXPRESS)


def test_a_joint_offer_a_foreign_bidder_and_unit_prices_are_shown_as_such(
    page: Page, database: Engine
) -> None:
    load_recorded_notices(database)
    contracts.load(
        database,
        relabelled(case("group-bid-with-a-foreign-bidder"), "21619/2026"),
        relabelled(case("unit-prices"), "21619/2026"),
    )
    page.goto(f"/tenders/{GAS_PIPELINE_DESIGN}")
    sign_in(page)

    lsg = region(page, "tender.bidders", 4).get_by_role("listitem").filter(has_text="LSG")
    expect(lsg).to_contain_text(MK["party.foreign"])
    joint_offer = (
        region(page, "tender.contracts", 2).get_by_role("listitem").filter(has_text="20-1187/76")
    )
    members = fact(joint_offer.first, "contract.groupMembers").get_by_role("listitem")
    expect(members).to_have_count(3)
    unit_prices = (
        region(page, "tender.awards", 2)
        .get_by_role("listitem")
        .filter(has_text="Набавка на електрична енергија")
    )
    expect(unit_prices.first).to_contain_text(MK["tender.unitPrices"])
    expect(fact(unit_prices.first, "tender.highestOffer")).to_have_text("6,38")


def test_an_unknown_tender_says_it_was_not_found(page: Page) -> None:
    page.goto("/tenders/42")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(MK["tender.notFound"])
