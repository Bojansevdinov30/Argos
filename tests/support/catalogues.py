"""The web app's message catalogues: one JSON file per language in web/src/locales.

Macedonian is the source language. Every other catalogue translates its keys.
"""

import json
from pathlib import Path
from typing import Any

from db import REPO_ROOT

LOCALES = REPO_ROOT / "web" / "src" / "locales"
SOURCE_LANGUAGE = "mk"

Catalogues = dict[str, dict[str, str]]


def load(directory: Path = LOCALES) -> Catalogues:
    """Every catalogue, by language code, as a flat map from dotted key to text."""
    return {
        path.stem: _flatten(json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(directory.glob("*.json"))
    }


def missing(catalogues: Catalogues, language: str) -> list[str]:
    """Keys the Macedonian catalogue has that the language lacks or leaves empty."""
    translated = {key for key, text in catalogues[language].items() if text.strip()}
    return sorted(catalogues[SOURCE_LANGUAGE].keys() - translated)


def unknown(catalogues: Catalogues, language: str) -> list[str]:
    """Keys the language has that the Macedonian catalogue doesn't."""
    return sorted(catalogues[language].keys() - catalogues[SOURCE_LANGUAGE].keys())


def _flatten(tree: dict[str, Any], prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for name, value in tree.items():
        key = f"{prefix}{name}"
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{key}."))
        elif isinstance(value, str):
            flat[key] = value
        else:
            raise ValueError(f"{key}: catalogue entries must be text, not {type(value).__name__}")
    return flat
