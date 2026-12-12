"""The code catalogue matches the written one, docs/indicator-catalogue.md, and its wording
passes the wording guard (ADR-0001).

The written catalogue is the source of truth: it lays out every entry the same way (its
"How an entry is laid out"), so this test reads its tables and fenced blocks and compares
them with `pipeline.catalogue`. The written catalogue may hold entries the code doesn't
compute yet; every entry the code has must match it.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

import pytest

from api.risk import EvidenceCard
from db import REPO_ROOT
from pipeline import catalogue
from pipeline.catalogue import (
    CATALOGUE,
    LANGUAGES,
    NO_DATA_SENTENCE,
    NOT_TRIGGERED_SENTENCE,
    Indicator,
)
from tests.support.wording import verdict_words

DOCUMENT = (REPO_ROOT / "docs" / "indicator-catalogue.md").read_text(encoding="utf-8")


@dataclass
class WrittenEntry:
    fields: dict[str, str]
    parameters: dict[str, Any] = field(default_factory=dict)
    no_data: list[tuple[str, str, str]] = field(default_factory=list)  # code, en, mk
    evidence: list[str] = field(default_factory=list)
    templates: list[str] = field(default_factory=list)  # mk, then en


def _section(text: str, heading: str) -> str:
    """The text under a heading, up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(f"\n{heading}\n") + len(heading) + 2
    end = re.search(rf"\n#{{1,{level}}} ", text[start:])
    return text[start : start + end.start()] if end else text[start:]


def _table(text: str) -> list[list[str]]:
    """The rows of the first Markdown table in the text, without its header."""
    lines = text[text.index("\n|") + 1 :].split("\n\n")[0].splitlines()
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def _fenced(text: str) -> list[str]:
    return re.findall(r"```text\n(.*?)\n```", text, re.DOTALL)


def _code(cell: str) -> list[str]:
    """The `code` spans of a table cell."""
    return re.findall(r"`([^`]+)`", cell)


def _written_entry(indicator_id: str) -> WrittenEntry:
    section = _section(_section(DOCUMENT, "## Indicators"), f"### {indicator_id}")
    entry = WrittenEntry(fields={name: value for name, value in _table(section)})
    entry.parameters = {
        _code(name)[0]: json.loads(_code(default)[0])
        for name, default, _reason in _table(_section(section, "#### Parameters"))
    }
    entry.no_data = [
        (_code(code)[0], en, mk) for code, en, mk in _table(_section(section, "#### No data"))
    ]
    entry.evidence = [
        name for row in _table(_section(section, "#### Evidence")) for name in _code(row[0])
    ]
    entry.templates = _fenced(_section(section, "#### Wording"))
    return entry


def test_the_code_catalogue_has_the_written_catalogue_version() -> None:
    match = re.search(r"Catalogue version: \*\*(\d+)\*\*", DOCUMENT)
    assert match
    assert int(match.group(1)) == catalogue.CATALOGUE_VERSION


def test_the_scheme_families_and_their_weights_are_the_written_ones() -> None:
    sentence = re.search(r"The five Scheme Families are (.*?), each with weight 1", DOCUMENT)
    assert sentence
    assert tuple(_code(sentence.group(1))) == catalogue.SCHEME_FAMILIES
    assert dict.fromkeys(catalogue.SCHEME_FAMILIES, 1) == catalogue.FAMILY_WEIGHTS


def test_the_shared_sentences_are_the_written_ones() -> None:
    shared = _section(DOCUMENT, "### Shared sentences")
    not_triggered, no_data = _fenced(shared)
    assert not_triggered == f"mk: {NOT_TRIGGERED_SENTENCE.mk}\nen: {NOT_TRIGGERED_SENTENCE.en}"
    assert no_data == f"mk: {NO_DATA_SENTENCE.mk}\nen: {NO_DATA_SENTENCE.en}"


def test_the_common_evidence_fields_are_the_written_ones() -> None:
    common = _section(DOCUMENT, "### Evidence common to every result")
    written = [name for row in _table(common) for name in _code(row[0])]
    assert list(catalogue.COMMON_EVIDENCE_FIELDS) == written


def test_the_apis_evidence_card_has_the_common_fields_and_then_only_a_few_more() -> None:
    """The API's card lists the common fields as fields of its own: they must not drift
    from the written ones. Its other fields name the indicator and its value."""
    fields = set(EvidenceCard.model_fields)
    assert set(catalogue.COMMON_EVIDENCE_FIELDS) <= fields
    assert fields - set(catalogue.COMMON_EVIDENCE_FIELDS) == {
        "indicator_name",
        "family",
        "value",
        "is_absolute",
    }


@pytest.mark.parametrize("indicator", CATALOGUE, ids=lambda indicator: indicator.id)
def test_each_code_entry_matches_its_written_entry(indicator: Indicator) -> None:
    written = _written_entry(indicator.id)

    assert _code(written.fields["ID"]) == [indicator.id]
    assert written.fields["Name (en)"] == indicator.name.en
    assert written.fields["Name (mk)"] == indicator.name.mk
    assert _code(written.fields["Scheme Family"]) == [indicator.family]
    assert _code(written.fields["Level"]) == [indicator.level]
    assert written.fields["Absolute or peer-relative"].startswith(
        "Absolute" if indicator.is_absolute else "Peer-relative"
    )
    assert _code(written.fields["Weight in family"]) == [str(indicator.weight)]
    assert written.parameters == dict(indicator.parameters)
    assert written.no_data == [
        (reason.code, reason.text.en, reason.text.mk) for reason in indicator.no_data_reasons
    ]
    assert written.evidence == list(indicator.evidence_fields)
    assert written.templates == [indicator.template.mk, indicator.template.en]


@pytest.mark.parametrize("indicator", CATALOGUE, ids=lambda indicator: indicator.id)
def test_each_template_names_only_written_placeholders_that_its_evidence_or_parameters_give(
    indicator: Indicator,
) -> None:
    section = _section(_section(DOCUMENT, "## Indicators"), f"### {indicator.id}")
    wording = _section(section, "#### Wording")
    placeholders_line = next(line for line in wording.splitlines() if line.startswith("Placeh"))
    written = {name.strip("{}") for name in _code(placeholders_line) if name.startswith("{")}

    for language in LANGUAGES:
        template = indicator.template.in_language(language)
        if template is not None:
            assert catalogue.placeholders(template) == written
    assert written <= set(indicator.evidence_fields) | set(indicator.parameters)


def test_the_shared_sentences_pass_the_wording_guard() -> None:
    texts = {
        f"{name}:{language}": text
        for name, wording in (
            ("not_triggered", NOT_TRIGGERED_SENTENCE),
            ("no_data", NO_DATA_SENTENCE),
        )
        for language in LANGUAGES
        if (text := wording.in_language(language)) is not None
    }
    assert texts
    assert {source: found for source, text in texts.items() if (found := verdict_words(text))} == {}


@pytest.mark.parametrize("indicator", CATALOGUE, ids=lambda indicator: indicator.id)
def test_every_template_name_and_no_data_text_passes_the_wording_guard(
    indicator: Indicator,
) -> None:
    wordings = {
        "name": indicator.name,
        "template": indicator.template,
        **{f"no_data:{reason.code}": reason.text for reason in indicator.no_data_reasons},
    }
    texts = {
        f"{name}:{language}": text
        for name, wording in wordings.items()
        for language in LANGUAGES
        if (text := wording.in_language(language)) is not None
    }
    assert {source: found for source, text in texts.items() if (found := verdict_words(text))} == {}
    assert "индикатор за ризик" in indicator.template.mk.lower()
    assert "за преглед" in indicator.template.mk
    assert "Risk Indicator" in indicator.template.en
    assert "for review" in indicator.template.en
