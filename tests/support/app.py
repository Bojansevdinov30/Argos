"""Building the web service for tests, configured the way production is."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import URL

from api.app import create_app
from api.settings import Settings


def make_settings(database_url: URL, web_dist: Path) -> Settings:
    return Settings(database_url=database_url, web_dist=web_dist)


def open_client(settings: Settings) -> TestClient:
    """A client for a fresh instance of the service. Use it as a context manager."""
    return TestClient(create_app(settings), base_url="https://testserver", follow_redirects=False)
