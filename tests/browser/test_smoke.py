"""Browser smoke tests: the access-code gate, the home page and the language switcher.

Expected text comes from the message catalogues, so rewording a string doesn't
break these tests.
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.support import catalogues
from tests.support.app import ACCESS_CODE
from tests.support.browser import assert_accessible

pytestmark = pytest.mark.browser

CATALOGUES = catalogues.load()
MK = CATALOGUES["mk"]
EN = CATALOGUES["en"]


def enter_the_code(page: Page, code: str, text: dict[str, str] = MK) -> None:
    page.get_by_label(text["gate.codeLabel"]).fill(code)
    page.get_by_role("button", name=text["gate.submit"]).click()


def test_a_visitor_enters_the_access_code_and_sees_the_home_page(page: Page) -> None:
    page.goto("/")
    expect(page).to_have_url(re.compile(r"/gate$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(MK["gate.title"])
    assert_accessible(page)

    enter_the_code(page, "a wrong code")
    expect(page.get_by_role("alert")).to_have_text(MK["gate.wrongCode"])
    assert_accessible(page)

    enter_the_code(page, ACCESS_CODE)
    expect(page).to_have_url(re.compile(r"/$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(MK["home.title"])
    expect(page.get_by_text(MK["banner.demo"])).to_be_visible()
    expect(page.get_by_label(MK["language.label"])).to_have_value("mk")
    expect(page.locator("html")).to_have_attribute("lang", "mk")
    expect(page).to_have_title(MK["app.title"])
    expect(page.locator('meta[name="robots"]')).to_have_attribute(
        "content", re.compile(r"\bnoindex\b")
    )


def test_after_the_gate_the_visitor_lands_on_the_page_they_asked_for(page: Page) -> None:
    page.goto("/tenders/42?lot=2")
    expect(page).to_have_url(re.compile(r"/gate\?next="))

    enter_the_code(page, ACCESS_CODE)

    expect(page).to_have_url(re.compile(r"/tenders/42\?lot=2$"))


def test_the_language_switcher_offers_every_fully_translated_language(page: Page) -> None:
    complete = [lang for lang in CATALOGUES if not catalogues.missing(CATALOGUES, lang)]
    page.goto("/gate")

    switcher = page.get_by_label(MK["language.label"])
    offered = switcher.locator("option").evaluate_all("options => options.map(o => o.value)")

    assert sorted(offered) == sorted(complete)


def test_a_visitor_switches_to_english_and_the_choice_is_remembered(page: Page) -> None:
    page.goto("/gate")

    page.get_by_label(MK["language.label"]).select_option("en")
    expect(page.get_by_role("heading", level=1)).to_have_text(EN["gate.title"])
    expect(page.locator("html")).to_have_attribute("lang", "en")

    enter_the_code(page, ACCESS_CODE, EN)

    expect(page.get_by_role("heading", level=1)).to_have_text(EN["home.title"])
    expect(page.get_by_text(EN["banner.demo"])).to_be_visible()
    expect(page).to_have_title(EN["app.title"])
