"""Browser smoke tests: the Tender page, on the recorded fixtures.

Labels come from the message catalogues and values from the fixtures, so rewording a
string doesn't break these tests.
"""

import hashlib
import re

import pytest
from playwright.sync_api import Locator, Page, expect
from sqlalchemy import Engine

from tests.support import catalogues
from tests.support.app import ACCESS_CODE
from tests.support.portal import RECORDING, load_recorded_notices

pytestmark = pytest.mark.browser

MK = catalogues.load()["mk"]
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, divided into 5 Lots
OFFICE_SUPPLIES = "2052b54b-569f-46c5-861b-a46139bfca4f"  # 21300/2026, estimate published


@pytest.fixture
def recorded_tenders(database: Engine) -> None:
    load_recorded_notices(database)


def sign_in(page: Page) -> None:
    page.get_by_label(MK["gate.codeLabel"]).fill(ACCESS_CODE)
    page.get_by_role("button", name=MK["gate.submit"]).click()


def fact(page: Page, label_key: str) -> Locator:
    """The value the page gives next to a label."""
    term = page.get_by_role("term").filter(has_text=re.compile(f"^{re.escape(MK[label_key])}$"))
    return term.locator("xpath=following-sibling::dd[1]")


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


@pytest.mark.usefixtures("recorded_tenders")
def test_a_published_estimate_is_shown_in_denars(page: Page) -> None:
    page.goto(f"/tenders/{OFFICE_SUPPLIES}")
    sign_in(page)

    expect(fact(page, "tender.estimatedValue")).to_contain_text(re.compile(r"1\.500\.000"))
    expect(page.get_by_role("listitem")).to_have_text([re.compile("Канцелариски материјали")])


def test_an_unknown_tender_says_it_was_not_found(page: Page) -> None:
    page.goto("/tenders/42")
    sign_in(page)

    expect(page.get_by_role("heading", level=1)).to_have_text(MK["tender.notFound"])
