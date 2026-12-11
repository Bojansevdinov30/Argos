"""Configuration of the web service, read from the environment."""

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import URL

import db

# The session secret signs session cookies: too short, and it can be guessed.
MIN_SESSION_SECRET_LENGTH = 32


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    # The one code the demo's visitors share (ADR-0001: everything behind one access code).
    access_code: str = field(repr=False)
    session_secret: str = field(repr=False)
    # The built web app (`npm run build` in web/).
    web_dist: Path = db.REPO_ROOT / "web" / "dist"

    @classmethod
    def from_env(cls) -> "Settings":
        """Read the settings from the environment, or else from the repo's git-ignored `.env`."""
        session_secret = db.required_env("ARGOS_SESSION_SECRET")
        if len(session_secret) < MIN_SESSION_SECRET_LENGTH:
            raise RuntimeError(
                f"ARGOS_SESSION_SECRET must be at least {MIN_SESSION_SECRET_LENGTH} characters."
            )
        return cls(
            database_url=db.database_url(),
            access_code=db.required_env("ARGOS_ACCESS_CODE"),
            session_secret=session_secret,
        )
