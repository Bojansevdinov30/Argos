"""For the browser smoke tests: the checks every screen of the web app must pass, and the
ways the tests find what a page shows, by the Macedonian catalogue's text."""

import json
import re
from typing import Any

from playwright.sync_api import Locator, Page

from db import REPO_ROOT
from tests.support import catalogues
from tests.support.app import ACCESS_CODE

AXE = REPO_ROOT / "web" / "node_modules" / "axe-core" / "axe.min.js"
FAILING_IMPACTS = {"serious", "critical"}
MK = catalogues.load()["mk"]


def filled(key: str, **values: object) -> str:
    """The Macedonian catalogue's text for `key`, its placeholders filled with the values."""
    text = MK[key]
    for name, value in values.items():
        text = text.replace(f"{{{{{name}}}}}", str(value))
    return text


def score_text(value: int) -> str:
    """A Risk Score as the page shows it."""
    return MK["risk.score"].replace("{{score}}", str(value))


def coverage_text(percent: int) -> str:
    """A coverage, in whole percent, as the page shows it."""
    share = MK["format.percent"].replace("{{value}}", str(percent))
    return MK["risk.coverage"].replace("{{coverage}}", share)


def sign_in(page: Page) -> None:
    """Pass the access gate the page is showing."""
    page.get_by_label(MK["gate.codeLabel"]).fill(ACCESS_CODE)
    page.get_by_role("button", name=MK["gate.submit"]).click()


def fact(page: Page | Locator, label_key: str) -> Locator:
    """The value the page (or a part of it) gives next to a label."""
    term = page.get_by_role("term").filter(has_text=re.compile(f"^{re.escape(MK[label_key])}$"))
    return term.locator("xpath=following-sibling::dd[1]")


def region(page: Page, key: str, total: int | None = None) -> Locator:
    """The section whose heading is the catalogue's text for `key`, with this total."""
    name = MK[key] if total is None else MK[key].replace("{{total}}", str(total))
    return page.get_by_role("region", name=name)


def assert_accessible(page: Page) -> None:
    """Run axe on the page as it is now, and fail on any serious or critical violation."""
    if not AXE.is_file():
        raise AssertionError(f"axe-core is missing at {AXE}: run `npm ci` in web/.")
    if not page.evaluate("() => typeof window.axe !== 'undefined'"):
        page.add_script_tag(path=AXE)
    results: dict[str, Any] = page.evaluate("async () => await axe.run(document)")
    failing = [
        {
            "rule": violation["id"],
            "impact": violation["impact"],
            "help": violation["help"],
            "where": [node["target"] for node in violation["nodes"]],
        }
        for violation in results["violations"]
        if violation["impact"] in FAILING_IMPACTS
    ]
    assert not failing, f"Accessibility violations on {page.url}:\n" + json.dumps(
        failing, ensure_ascii=False, indent=2
    )


def assert_fits_the_viewport(page: Page) -> None:
    """Fail when the page is wider than the screen, so a phone would have to scroll sideways."""
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 0, f"{page.url} is {overflow}px wider than the screen"
