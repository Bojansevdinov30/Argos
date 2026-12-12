"""Configuration of the web service, read from the environment."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import URL

import db

# The hackathon's OpenAI-compatible model proxy, and the team's chat instance on it.
DEFAULT_LLM_BASE_URL = "https://litellm.vezilka.ai/v1"
DEFAULT_LLM_MODEL = "qwen4-4"


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    # The built web app (`npm run build` in web/).
    web_dist: Path = db.REPO_ROOT / "web" / "dist"
    # The assistant's model. Without a key the assistant answers 503 and the rest works.
    llm_api_key: str | None = field(default=None, repr=False)
    llm_base_url: str = DEFAULT_LLM_BASE_URL
    llm_model: str = DEFAULT_LLM_MODEL

    @classmethod
    def from_env(cls) -> "Settings":
        """Read the settings from the environment, or else from the repo's git-ignored `.env`."""
        db.load_env()
        return cls(
            database_url=db.database_url(),
            llm_api_key=os.environ.get("LITELLM_API_KEY", "").strip() or None,
            llm_base_url=os.environ.get("LITELLM_BASE_URL", "").strip() or DEFAULT_LLM_BASE_URL,
            llm_model=os.environ.get("QWEN_MODEL", "").strip() or DEFAULT_LLM_MODEL,
        )
