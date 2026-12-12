"""Browser smoke tests: the graph of Awards, drawn as a graph, and the same pairs as a table.

The page fixture runs axe and the sideways scroll check on the screen each test ends on, at
phone and at desktop size. Labels come from the message catalogues.
"""

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import Engine

from tests.support import contracts
from tests.support.browser import MK, assert_accessible, filled
from tests.support.contracts import case

pytestmark = pytest.mark.browser

TOZ_MK = "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје"


def test_the_header_links_to_the_graph_which_draws_the_awards(page: Page, database: Engine) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))
    page.goto("/")
    page.get_by_role("navigation", name=MK["nav.label"]).get_by_role(
        "link", name=MK["nav.model"]
    ).click()

    expect(page).to_have_url(re.compile("/model$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(MK["model.title"])
    expect(page.get_by_text(MK["model.experimental"])).to_be_visible()
    expect(page.get_by_text(MK["model.notScored"])).to_be_visible()
    views = page.get_by_role("navigation", name=MK["model.viewsLabel"])
    expect(views.get_by_role("link", name=MK["model.view.graph"])).to_have_attribute(
        "aria-current", "page"
    )
    expect(page.locator(".graph__canvas canvas")).to_be_visible()
    expect(page.get_by_label(MK["model.find"])).to_be_visible()


def test_the_table_view_lists_the_pairs_with_links_to_their_pages(
    page: Page, database: Engine
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))
    page.goto("/model")
    assert_accessible(page)
    page.get_by_role("navigation", name=MK["model.viewsLabel"]).get_by_role(
        "link", name=MK["model.view.table"]
    ).click()

    expect(page).to_have_url(re.compile(r"/model\?view=table$"))
    expect(page.get_by_role("link", name=TOZ_MK)).to_be_visible()
    pairs = page.locator(".ranking > li").count()
    table = page.get_by_role("region", name=filled("model.table.mostContracts", count=pairs))
    expect(table.get_by_role("link", name=TOZ_MK)).to_be_visible()
    row = table.get_by_role("listitem").filter(has=page.get_by_role("link", name=TOZ_MK))
    expect(row).to_contain_text(filled("model.tip.contracts_one", count=1))
