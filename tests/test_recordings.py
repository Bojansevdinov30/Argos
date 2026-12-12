"""The recorded portal responses: one recording for every record kind, made by the very
requests Argos sends, with no personal data left in them. The same goes for the cases
copied from a backfill's snapshot log."""

import json
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl

import pytest

from pipeline.snapshots import search_model
from scraper.kinds import KINDS, KINDS_BY_NAME, NOTICES
from scraper.portal import DateWindow
from tests.fixtures.copy_from_log import SETS, CaseSet
from tests.fixtures.record_e_nabavki import (
    EMAIL,
    MASKED_EMAIL,
    PERSONAL_FIELDS,
    PLACEHOLDERS,
    personal_number,
)
from tests.support.portal import FIXTURES, load_recording, portal_client, recorded_kinds, replay
from tests.support.virtual_time import run_virtual

RESPONSES = sorted(p for p in FIXTURES.glob("*/*.json") if p.name != "exchanges.json")


def test_every_record_kind_has_a_recording() -> None:
    assert recorded_kinds() == sorted(kind.name for kind in KINDS)


@pytest.mark.parametrize("name", [kind.name for kind in KINDS if kind is not NOTICES])
def test_each_kinds_requests_are_the_ones_the_portal_answered_when_recorded(name: str) -> None:
    """The first list page and the detail record of each row that has one: the recording
    is the live portal's own answer to exactly these requests, and to no others."""
    kind = KINDS_BY_NAME[name]
    recording = load_recording(FIXTURES / name)

    async def run() -> list[bytes]:
        async with portal_client(replay(recording)) as client:
            page = await client.list_page(
                kind.list_request(recording.window, 0, recording.page_length)
            )
            rows = [kind.detail.for_row(row) for row in page.rows] if kind.detail else []
            details = [await client.fetch(r) for r in dict.fromkeys(r for r in rows if r)]
            return [response.content for response in [page.response, *details]]

    contents = run_virtual(run())

    assert contents == [exchange.content for exchange in recording.exchanges]


@pytest.mark.parametrize("name", sorted(SETS))
def test_each_copied_case_is_kept_under_the_request_argos_sent_for_it(name: str) -> None:
    """The copied cases are the ones copy_from_log names, each under the detail request for
    its record, or under the request of the list page its row was on."""
    case_set = SETS[name]
    index = json.loads((FIXTURES / name / "cases.json").read_text(encoding="utf-8"))

    assert index["url"] == case_set.url
    assert {case: entry["record_id"] for case, entry in index["cases"].items()} == {
        case: record_id for case, (record_id, _) in case_set.cases.items()
    }
    for case, entry in index["cases"].items():
        if case_set.detail is not None:
            assert entry["request_body"] == case_set.detail.request(entry["record_id"]).body
        else:
            row = json.loads((FIXTURES / name / f"{case}.json").read_text(encoding="utf-8"))
            assert row["Id"] == entry["record_id"]
            assert entry["request_body"] == _list_request_like(case_set, entry["request_body"])


def _list_request_like(case_set: CaseSet, body: str) -> str:
    """The request Argos sends for the list page of the set's kind with this body's period,
    start and length. Contracts and Direct Purchases share one list URL: the set's kind is
    the one whose search model the body's matches."""
    fields = dict(parse_qsl(body, keep_blank_values=True))
    model = search_model(body)
    window = DateWindow(
        datetime.strptime(str(model["PeriodFrom"]), "%d.%m.%Y").date(),
        datetime.strptime(str(model["PeriodTo"]), "%d.%m.%Y").date(),
    )
    (kind,) = [
        kind
        for kind in KINDS
        if kind.list_url == case_set.url and kind.search_model(window) == model
    ]
    return kind.list_request(window, int(fields["start"]), int(fields["length"])).body


@pytest.mark.parametrize("path", RESPONSES, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_no_recording_holds_personal_data(path: Any) -> None:
    unmasked: set[str] = set()
    _check(json.loads(path.read_text(encoding="utf-8")), None, "", unmasked)

    assert not unmasked


def _check(value: Any, key: str | None, where: str, unmasked: set[str]) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _check(item, name, f"{where}.{name}", unmasked)
    elif isinstance(value, list):
        for item in value:
            _check(item, key, f"{where}[]", unmasked)
    elif personal_number(key, value):  # A number field holding what could be an ЕМБГ
        unmasked.add(where)
    elif isinstance(value, str):
        if key in PERSONAL_FIELDS and value not in PLACEHOLDERS | {""}:
            unmasked.add(where)  # Where, never what
        if any(match != MASKED_EMAIL for match in EMAIL.findall(value)):
            unmasked.add(where)
