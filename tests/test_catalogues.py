"""The catalogue check: Macedonian is complete, English keeps up, Albanian catches up.

A string missing in English fails the build. A string missing in Albanian is only
listed (as a TranslationGap warning in the test summary) until #49 translates it.
"""

import json
import warnings
from pathlib import Path

from tests.support.catalogues import SOURCE_LANGUAGE, load, missing, unknown


class TranslationGap(UserWarning):
    pass


def test_english_has_every_macedonian_string() -> None:
    assert missing(load(), "en") == []


def test_no_catalogue_has_strings_that_macedonian_lacks() -> None:
    catalogues = load()
    strays = {language: unknown(catalogues, language) for language in catalogues}
    assert {language: keys for language, keys in strays.items() if keys} == {}


def test_albanian_is_present_and_its_missing_strings_are_listed() -> None:
    catalogues = load()
    assert {SOURCE_LANGUAGE, "en", "sq"} <= catalogues.keys()

    gaps = missing(catalogues, "sq")
    if gaps:
        warnings.warn(
            f"Albanian still needs {len(gaps)} strings: {', '.join(gaps)}",
            TranslationGap,
            stacklevel=1,
        )


def test_the_check_finds_strings_a_translation_lacks_or_leaves_empty(tmp_path: Path) -> None:
    write(tmp_path, "mk", {"gate": {"title": "Пристап", "submit": "Влези"}, "intro": "Добредојде"})
    write(tmp_path, "en", {"gate": {"title": "Access", "submit": " "}, "outro": "Bye"})

    catalogues = load(tmp_path)

    assert missing(catalogues, "en") == ["gate.submit", "intro"]
    assert unknown(catalogues, "en") == ["outro"]


def write(directory: Path, language: str, catalogue: dict[str, object]) -> None:
    (directory / f"{language}.json").write_text(json.dumps(catalogue), encoding="utf-8")
