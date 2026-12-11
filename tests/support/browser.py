"""Checks every screen of the web app must pass, in the browser smoke tests."""

import json
from typing import Any

from playwright.sync_api import Page

from db import REPO_ROOT

AXE = REPO_ROOT / "web" / "node_modules" / "axe-core" / "axe.min.js"
FAILING_IMPACTS = {"serious", "critical"}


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
