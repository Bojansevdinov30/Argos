"""Building the web service for tests, configured the way production is."""

import secrets
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import URL

from api.app import create_app
from api.settings import Settings

# Cyrillic on purpose: the shared code may be in Macedonian.
ACCESS_CODE = "Аргос-демо-2026"


def make_settings(database_url: URL, web_dist: Path) -> Settings:
    return Settings(
        database_url=database_url,
        access_code=ACCESS_CODE,
        session_secret=secrets.token_urlsafe(32),
        web_dist=web_dist,
    )


def open_client(settings: Settings) -> TestClient:
    """A client for a fresh instance of the service. Use it as a context manager."""
    # HTTPS, as in production, so the session cookie's Secure flag applies.
    return TestClient(create_app(settings), base_url="https://testserver", follow_redirects=False)
