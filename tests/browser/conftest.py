"""Browser smoke tests: a real Chromium against the built web app, served by the API.

Every test runs twice, on a phone-sized and a desktop-sized screen. Whatever screen a
test ends on must then pass an automated accessibility check (axe, failing on serious
or critical violations) and fit the screen without sideways scrolling, so every later
screen inherits both checks. Call `assert_accessible` mid-test for screens passed
through on the way.

Needs the web app built with every page (`npm run build:all-pages` in web/) and Chromium
(`uv run playwright install chromium`).
"""

import socket
import threading
import time
from collections.abc import Callable, Iterator

import pytest
import uvicorn
from playwright.sync_api import BrowserContext, Page
from sqlalchemy import URL

from api.app import create_app
from db import REPO_ROOT
from tests.support.app import make_settings
from tests.support.browser import assert_accessible, assert_fits_the_viewport

WEB_DIST = REPO_ROOT / "web" / "dist"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}


@pytest.fixture(scope="session")
def live_server(throwaway_database_url: URL) -> Iterator[str]:
    """The whole service (API and built web app) on a local port, for the run's database."""
    if not (WEB_DIST / "index.html").is_file():
        pytest.fail(
            "Browser tests need the built web app: run `npm run build:all-pages` in web/.", False
        )

    app = create_app(make_settings(throwaway_database_url, WEB_DIST))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            pytest.fail("The service did not start for the browser tests.", False)
        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}"

    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(params=[PHONE, DESKTOP], ids=["phone", "desktop"])
def page(
    new_context: Callable[..., BrowserContext],
    live_server: str,
    request: pytest.FixtureRequest,
) -> Iterator[Page]:
    context = new_context(base_url=live_server, viewport=request.param)
    page = context.new_page()
    yield page
    assert_accessible(page)
    assert_fits_the_viewport(page)
