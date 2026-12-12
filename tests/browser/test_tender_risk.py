"""Browser smoke tests: a Tender's Risk Scores and its Risk Indicator results, with the
evidence card each result opens.

Labels come from the message catalogues and sentences from the API, so rewording a string
doesn't break these tests. No recorded Contract belongs to a recorded notice, so the tests
with Contracts relabel recorded ones (tests/support/contracts.py: `relabelled`).
"""

import hashlib
import re

import pytest
from playwright.sync_api import Locator, Page, expect
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.browser import MK, fact, region, sign_in
from tests.support.contracts import relabelled
from tests.support.portal import RECORDING, load_recorded_notices

pytestmark = pytest.mark.browser

X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided into 5 Lots
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
HYGIENE_LOTS_1_2 = "a2e2537d-0017-4136-b8d2-232c40f3eefd"  # Lots 1 and 2, one offer each
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
NOTICE_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/"


def score(value: int) -> str:
    return MK["risk.score"].replace("{{score}}", str(value))


def coverage(percent: int) -> str:
    share = MK["format.percent"].replace("{{value}}", str(percent))
    return MK["risk.coverage"].replace("{{coverage}}", share)


def open_result(page: Page, lot: int) -> Locator:
    """Open the evidence card of the Lot's single_offer result, and return the card."""
    title = MK["singleOffer.title"].replace("{{number}}", str(lot))
    title = title.replace("{{indicator}}", "Само една понуда")
    heading = re.escape(MK["risk.results"].split("{{")[0])
    results = page.get_by_role("region", name=re.compile(f"^{heading}"))
    item = results.get_by_role("listitem").filter(has_text=title).first
    item.locator("summary").click()
    return item


def test_a_visitor_sees_a_tenders_risk_scores_and_opens_an_evidence_card(
    page: Page, database: Engine
) -> None:
    load_recorded_notices(database)
    records = [relabelled(record, "21617/2026") for record in contracts.recorded_contracts()]
    contracts.load(database, *records)
    page.goto(f"/tenders/{X_RAY_SUPPLIES}")
    sign_in(page)

    scores = region(page, "risk.scores")
    # Lots 1-3 had one offer each; Lots 4 and 5 have no Contract record yet.
    expect(fact(scores, "risk.composite")).to_have_text(f"{score(100)}{coverage(12)}")
    expect(fact(scores, "schemeFamily.procedural_abuse")).to_have_text(
        f"{score(100)}{coverage(60)}"
    )
    for family in ("restrictive_specification", "collusion", "connected_supplier"):
        expect(fact(scores, f"schemeFamily.{family}")).to_have_text(
            f"{MK['risk.noData']}{coverage(0)}"
        )

    results = region(page, "risk.results", 5)
    expect(results.locator("summary")).to_have_count(5)
    card = open_result(page, 1)
    expect(card).to_contain_text("е поднесена само една понуда")
    expect(card).to_contain_text(MK["risk.state.triggered"])
    expect(fact(card, "risk.coverageFlag")).to_have_text(MK["risk.hasData"])
    expect(card.get_by_role("link", name=MK["risk.sourceLink"])).to_have_attribute(
        "href", f"{CONTRACT_PAGE}{HYGIENE_LOTS_1_2}"
    )
    expect(card.locator("code.hash").first).to_have_text(
        hashlib.sha256(records[0].content).hexdigest()
    )
    expect(fact(card, "source.fetched").first.locator("time")).to_have_attribute(
        "datetime", re.compile(r"^\d{4}-\d{2}-\d{2}T")
    )


def test_a_tender_without_data_shows_no_data_in_words_never_0(page: Page, database: Engine) -> None:
    load_recorded_notices(database)
    page.goto(f"/tenders/{COMPUTERS}")
    sign_in(page)

    scores = region(page, "risk.scores")
    expect(fact(scores, "risk.composite")).to_have_text(f"{MK['risk.noData']}{coverage(0)}")
    expect(fact(scores, "schemeFamily.procedural_abuse")).to_have_text(
        f"{MK['risk.noData']}{coverage(0)}"
    )
    expect(scores).not_to_contain_text(score(0))

    card = open_result(page, 1)
    expect(card).to_contain_text(MK["risk.state.no_data"])
    expect(card).to_contain_text("Argos сѐ уште нема договор за овој дел")
    expect(fact(card, "risk.coverageFlag")).to_have_text(MK["risk.hasNoData"])
    expect(card.get_by_role("link", name=MK["risk.sourceLink"])).to_have_attribute(
        "href", f"{NOTICE_PAGE}{COMPUTERS}/14"
    )
    expect(card.locator("code.hash")).to_have_text(
        hashlib.sha256(RECORDING.notice("21618/2026").content).hexdigest()
    )
