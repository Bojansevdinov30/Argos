"""Browser smoke tests: the home page, open to every visitor, and the language switcher.

Expected text comes from the message catalogues, so rewording a string doesn't
break these tests.
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.support import catalogues

pytestmark = pytest.mark.browser

CATALOGUES = catalogues.load()
MK = CATALOGUES["mk"]
EN = CATALOGUES["en"]


def test_a_visitor_opens_the_link_and_sees_the_home_page(page: Page) -> None:
    page.goto("/")

    expect(page).to_have_url(re.compile(r"/$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(MK["home.title"])
    expect(page.get_by_text(MK["banner.demo"])).to_be_visible()
    expect(page.get_by_label(MK["language.label"])).to_have_value("mk")
    expect(page.locator("html")).to_have_attribute("lang", "mk")
    expect(page).to_have_title(MK["app.title"])
    expect(page.locator('meta[name="robots"]')).to_have_attribute(
        "content", re.compile(r"\bnoindex\b")
    )


def test_the_language_switcher_offers_every_fully_translated_language(page: Page) -> None:
    complete = [lang for lang in CATALOGUES if not catalogues.missing(CATALOGUES, lang)]
    page.goto("/")

    switcher = page.get_by_label(MK["language.label"])
    offered = switcher.locator("option").evaluate_all("options => options.map(o => o.value)")

    assert sorted(offered) == sorted(complete)


def test_a_visitor_switches_to_english_and_the_choice_is_remembered(page: Page) -> None:
    page.goto("/")

    page.get_by_label(MK["language.label"]).select_option("en")
    expect(page.get_by_role("heading", level=1)).to_have_text(EN["home.title"])
    expect(page.locator("html")).to_have_attribute("lang", "en")

    page.reload()

    expect(page.get_by_role("heading", level=1)).to_have_text(EN["home.title"])
    expect(page.get_by_text(EN["banner.demo"])).to_be_visible()
    expect(page).to_have_title(EN["app.title"])
