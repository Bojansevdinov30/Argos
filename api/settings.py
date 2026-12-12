"""Configuration of the web service, read from the environment."""

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import URL

import db


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    # The built web app (`npm run build` in web/).
    web_dist: Path = db.REPO_ROOT / "web" / "dist"

    @classmethod
    def from_env(cls) -> "Settings":
        """Read the settings from the environment, or else from the repo's git-ignored `.env`."""
        return cls(database_url=db.database_url())
