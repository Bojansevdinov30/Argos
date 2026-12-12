"""Record the e-nabavki fixtures: real portal responses, with personal data masked.

Run it deliberately, by hand, only when fixtures need refreshing:

    uv run python -m tests.fixtures.record_e_nabavki [KIND ...]

With no kinds named it records every kind. For each kind it fetches one small window
from the live portal through the real client (the first list page, two rows long, and
the detail record of each row that has one), masks every personal field, and rewrites
tests/fixtures/e_nabavki/<kind>/. Notices get a window of their own and one extra
notice (see NOTICES_WINDOW). Tests never run this and never reach the live site: they
replay what it wrote (see tests/support/portal.py).
"""

import asyncio
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

from pipeline.reading import could_be_embg
from scraper.kinds import KINDS, KINDS_BY_NAME, NOTICE_DETAIL, NOTICES, RecordKind
from scraper.portal import DateWindow, PortalClient, RawResponse

FIXTURES = Path(__file__).parent / "e_nabavki"
# A Saturday with three notices: an open procedure, and a simplified open procedure
# undivided and divided into Lots. A page length of 2 makes the list take two pages.
NOTICES_WINDOW = DateWindow(date(2026, 12, 5), date(2026, 12, 5))
# Notices recorded on their own, outside the window, for cases it lacks: 21300/2026,
# whose Buyer published its estimate (none of the window's three did).
EXTRA_NOTICES = ("2052b54b-569f-46c5-861b-a46139bfca4f",)
# Every other kind: the newest two records of a week in which each kind has some.
WINDOW = DateWindow(date(2026, 12, 1), date(2026, 12, 7))
PAGE_LENGTH = 2
MAX_RATE = 1.0  # requests per second: there is no hurry for a few dozen requests

MASKED_PERSON = "Маскирано Лице"
MASKED_PHONE = "000 000 000"
MASKED_EMAIL = "masked@example.invalid"
MASKED_ID = "00000000-0000-0000-0000-000000000000"
# Fields that name a person or hold a contact (ADR-0004: Contact Persons and Signers are
# never stored in the clear). Every value they hold is replaced, whatever its shape.
# Despite their names, PersonInCharge and ProcureInChargePerson in the Contract, Annex
# and realized-Contract lists hold the Supplier, the same company as VendorName: public
# record, so they stay.
PERSON_FIELDS = {
    "ContactPerson",
    "AuthorizedPersonFullName",
    "CommissionMembersNames",
    "CompetitionCommissionMember",
    "RealizationPersonMembersNames",
    "FullName",  # A Beneficial Owner's name
    "SurName",  # Members of a joint Offer and subcontractors carry a surname field
    "Username",
}
PHONE_FIELDS = {
    "ContactPhone",
    "ContactFax",
    "AuthorizedPersonPhone",
    "ContractingInstitutionPhone",
    "Phone",
    "Fax",
    "Mobile",
}
EMAIL_FIELDS = {"ContactEmail", "AuthorizedPersonEmail", "ContractingInstitutionEmail", "Email"}
ID_FIELDS = {"UserId"}  # The portal account of the person who published the record
_PLACEHOLDERS = (
    (PERSON_FIELDS, MASKED_PERSON),
    (PHONE_FIELDS, MASKED_PHONE),
    (EMAIL_FIELDS, MASKED_EMAIL),
    (ID_FIELDS, MASKED_ID),
)
PERSONAL_FIELDS = PERSON_FIELDS | PHONE_FIELDS | EMAIL_FIELDS | ID_FIELDS
# Fields for a party's registration or tax number (ЕМБС, ЕДБ, or a foreign one). A value
# that could be a person's ЕМБГ is masked, by the rule the pipeline applies
# (pipeline.reading.could_be_embg). Members of a joint Offer and subcontractors have an
# "Embg" that holds a company's ЕМБС (7 digits) in every record seen: anything else there
# is masked too. VendorMB is the Supplier's ЕМБС in the rows of the Contracts and Direct
# Purchases lists, padded with spaces.
NUMBER_FIELDS = {"VendorEmb", "VendorMB", "Embs", "TaxNumber", "TaxNumberVendor", "Embg"}
MASKED_EMBG = "0000000000000"  # Not a date, so no ЕМБГ
PLACEHOLDERS = {placeholder for _, placeholder in _PLACEHOLDERS}
# A backstop: an e-mail address anywhere else, in free text included.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def main(names: list[str]) -> None:
    kinds = [KINDS_BY_NAME[name] for name in names] if names else list(KINDS)
    asyncio.run(_record_all(kinds))


async def _record_all(kinds: list[RecordKind]) -> None:
    async with PortalClient(max_rate=MAX_RATE, connections=1) as portal:
        for kind in kinds:
            await _record(portal, kind)


async def _record(portal: PortalClient, kind: RecordKind) -> None:
    window = NOTICES_WINDOW if kind is NOTICES else WINDOW
    responses: list[RawResponse] = []
    rows: list[dict[str, Any]] = []
    start = 0
    while True:  # Every page for notices, the first page for every other kind
        page = await portal.list_page(
            kind.list_request(window if kind.dated else None, start, PAGE_LENGTH)
        )
        responses.append(page.response)
        rows += page.rows
        start += PAGE_LENGTH
        if kind is not NOTICES or not page.rows or start >= page.total:
            break
    if kind.detail is not None:
        requests = [kind.detail.for_row(row) for row in rows]
        for request in dict.fromkeys(r for r in requests if r is not None):
            responses.append(await portal.fetch(request))
    extra = EXTRA_NOTICES if kind is NOTICES else ()
    for entity_id in extra:
        responses.append(await portal.fetch(NOTICE_DETAIL.request(entity_id)))
    _write(kind, window if kind.dated else None, responses, extra)


def _write(
    kind: RecordKind,
    window: DateWindow | None,
    responses: list[RawResponse],
    extra: tuple[str, ...],
) -> None:
    directory = FIXTURES / kind.name
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.json"):
        old.unlink()
    exchanges = []
    for number, response in enumerate(responses):
        name = f"{number:02d}-{_describe(kind, response)}.json"
        body = mask(json.loads(response.content))
        _check_masked(response, body)
        _write_json(directory / name, body)
        exchanges.append(
            {"url": response.url, "request_body": response.request_body, "response": name}
        )
        print(f"Recorded {kind.name}/{name}")
    index: dict[str, Any] = {
        "recorded_on": date.today().isoformat(),
        "kind": kind.name,
        "window": (
            {"first": window.first.isoformat(), "last": window.last.isoformat()} if window else None
        ),
        "page_length": PAGE_LENGTH,
    }
    if extra:
        index["extra_notices"] = list(extra)
    index["exchanges"] = exchanges
    _write_json(directory / "exchanges.json", index)


def mask(value: Any, key: str | None = None) -> Any:
    """The JSON value with every personal field replaced by a fixed placeholder."""
    if isinstance(value, dict):
        return {name: mask(item, name) for name, item in value.items()}
    for fields, placeholder in _PLACEHOLDERS:
        if key in fields:
            return _replace(value, placeholder)
    if personal_number(key, value):
        return MASKED_EMBG
    if isinstance(value, list):
        return [mask(item, key) for item in value]
    if isinstance(value, str):
        return EMAIL.sub(MASKED_EMAIL, value)
    return value


def personal_number(key: str | None, value: Any) -> bool:
    """Whether a number field holds what could be a person's ЕМБГ (its placeholder aside)."""
    if key not in NUMBER_FIELDS or isinstance(value, dict | list):
        return False
    if value is None or value in ("", MASKED_EMBG):
        return False
    if key == "Embg":
        return not (isinstance(value, str) and re.fullmatch(r"\d{7}", value))
    return could_be_embg(value)


def _replace(value: Any, placeholder: str) -> Any:
    if isinstance(value, list):
        return [placeholder for _ in value]
    return placeholder if value not in (None, "") else value


def _check_masked(response: RawResponse, masked: Any) -> None:
    """Fail loudly if a value from a personal field survived the masking anywhere."""
    personal: set[str] = set()
    _collect_personal(json.loads(response.content), None, personal)
    places: set[str] = set()
    _find(masked, "", personal, places)
    if places:  # Name where, never what: the value is personal
        raise SystemExit(f"Masking missed personal values in {response.url}, at {sorted(places)}.")


def _find(value: Any, path: str, personal: set[str], places: set[str]) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _find(item, f"{path}.{name}", personal, places)
    elif isinstance(value, list):
        for item in value:
            _find(item, f"{path}[]", personal, places)
    elif isinstance(value, str) and any(item in value for item in personal):
        places.add(path)


def _collect_personal(value: Any, key: str | None, found: set[str]) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _collect_personal(item, name, found)
    elif isinstance(value, list):
        for item in value:
            _collect_personal(item, key, found)
    elif isinstance(value, str) and len(value) > 3:
        # A placeholder is no secret: the portal itself puts the nil id in UserId at times
        if key in PERSONAL_FIELDS and value not in PLACEHOLDERS:
            found.add(value)
        if personal_number(key, value):
            found.add(value)
        found.update(match.group() for match in EMAIL.finditer(value))


def _describe(kind: RecordKind, response: RawResponse) -> str:
    body = json.loads(response.content)
    if isinstance(body, dict) and "recordsTotal" in body:
        start = re.search(r"(?:^|&)start=(\d+)", response.request_body)
        return f"{kind.name}-list-start-{start.group(1) if start else 'unknown'}"
    if kind is NOTICES:
        number = str(body.get("DecisionNumber", "unknown")) if isinstance(body, dict) else "?"
        return f"notice-{number.replace('/', '-')}"
    record_id = next(iter(json.loads(response.request_body).values()), "unknown")
    return f"{kind.name}-detail-{str(record_id)[:8]}"


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
