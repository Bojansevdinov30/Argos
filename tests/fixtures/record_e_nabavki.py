"""Record the e-nabavki fixtures: real portal responses, with personal data masked.

Run it deliberately, by hand, only when the fixtures need refreshing:

    uv run python -m tests.fixtures.record_e_nabavki

It fetches one small window from the live portal through the real client, masks every
personal field, and rewrites tests/fixtures/e_nabavki/notices/. Tests never run it and
never reach the live site: they replay what it wrote (see tests/support/portal.py).
"""

import json
import re
from datetime import date
from itertools import chain
from pathlib import Path
from typing import Any

from scraper.portal import DateWindow, PortalClient, RawResponse

FIXTURES = Path(__file__).parent / "e_nabavki" / "notices"
# A Saturday with three notices: an open procedure, and a simplified open procedure
# undivided and divided into Lots. A page length of 2 makes the list take two pages.
WINDOW = DateWindow(date(2026, 12, 5), date(2026, 12, 5))
PAGE_LENGTH = 2
# Notices recorded on their own, outside the window, for cases it lacks: 21300/2026,
# whose Buyer published its estimate (none of the window's three did).
EXTRA_NOTICES = ("2052b54b-569f-46c5-861b-a46139bfca4f",)
MAX_RATE = 1.0  # requests per second: there is no hurry for six requests

MASKED_PERSON = "Маскирано Лице"
MASKED_PHONE = "000 000 000"
MASKED_EMAIL = "masked@example.invalid"
# Fields that name a person or hold a contact (ADR-0004: Contact Persons are never
# stored in the clear). Every value they hold is replaced, whatever its shape.
_PERSON_FIELDS = {
    "ContactPerson",
    "AuthorizedPersonFullName",
    "CommissionMembersNames",
    "CompetitionCommissionMember",
    "RealizationPersonMembersNames",
}
_PHONE_FIELDS = {
    "ContactPhone",
    "ContactFax",
    "AuthorizedPersonPhone",
    "ContractingInstitutionPhone",
}
_EMAIL_FIELDS = {"ContactEmail", "AuthorizedPersonEmail", "ContractingInstitutionEmail"}
# A backstop: an e-mail address anywhere else, in free text included.
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for old in FIXTURES.glob("*.json"):
        old.unlink()

    exchanges = []
    with PortalClient(max_rate=MAX_RATE, page_length=PAGE_LENGTH) as portal:
        responses = chain(portal.notices(WINDOW), map(portal.notice, EXTRA_NOTICES))
        for number, response in enumerate(responses):
            name = f"{number:02d}-{_describe(response)}.json"
            body = mask(json.loads(response.content))
            _check_masked(response, body)
            _write_json(FIXTURES / name, body)
            exchanges.append(
                {"url": response.url, "request_body": response.request_body, "response": name}
            )
            print(f"Recorded {name}")

    _write_json(
        FIXTURES / "exchanges.json",
        {
            "recorded_on": date.today().isoformat(),
            "window": {"first": WINDOW.first.isoformat(), "last": WINDOW.last.isoformat()},
            "page_length": PAGE_LENGTH,
            "extra_notices": list(EXTRA_NOTICES),
            "exchanges": exchanges,
        },
    )


def mask(value: Any, key: str | None = None) -> Any:
    """The JSON value with every personal field replaced by a fixed placeholder."""
    if isinstance(value, dict):
        return {name: mask(item, name) for name, item in value.items()}
    for fields, placeholder in (
        (_PERSON_FIELDS, MASKED_PERSON),
        (_PHONE_FIELDS, MASKED_PHONE),
        (_EMAIL_FIELDS, MASKED_EMAIL),
    ):
        if key in fields:
            return _replace(value, placeholder)
    if isinstance(value, list):
        return [mask(item) for item in value]
    if isinstance(value, str):
        return _EMAIL.sub(MASKED_EMAIL, value)
    return value


def _replace(value: Any, placeholder: str) -> Any:
    if isinstance(value, list):
        return [placeholder for _ in value]
    return placeholder if value not in (None, "") else value


def _check_masked(response: RawResponse, masked: Any) -> None:
    """Fail loudly if a value from a personal field survived the masking anywhere."""
    personal: set[str] = set()
    _collect_personal(json.loads(response.content), None, personal)
    text = json.dumps(masked, ensure_ascii=False)
    leaked = sorted(value for value in personal if value in text)
    if leaked:
        raise SystemExit(f"Masking missed {len(leaked)} personal value(s) in {response.url}.")


def _collect_personal(value: Any, key: str | None, found: set[str]) -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _collect_personal(item, name, found)
    elif isinstance(value, list):
        for item in value:
            _collect_personal(item, key, found)
    elif isinstance(value, str) and len(value) > 3:
        if key in _PERSON_FIELDS | _PHONE_FIELDS | _EMAIL_FIELDS:
            found.add(value)
        found.update(match.group() for match in _EMAIL.finditer(value))


def _describe(response: RawResponse) -> str:
    body = json.loads(response.content)
    if isinstance(body, dict) and "recordsTotal" in body:
        start = re.search(r"(?:^|&)start=(\d+)", response.request_body)
        return f"notices-list-start-{start.group(1) if start else 'unknown'}"
    number = str(body.get("DecisionNumber", "unknown")) if isinstance(body, dict) else "unknown"
    return f"notice-{number.replace('/', '-')}"


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
