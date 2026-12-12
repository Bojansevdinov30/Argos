"""Reading the portal's records: its dates, amounts and texts, and the keys built from names.

Every record kind writes these the same way, so every normaliser reads them here.

Data quirks handled here:
- Dates come as /Date(ms)/ or as ISO strings, the latter in Skopje time when they
  carry no offset. .NET's DateTime.MinValue stands for "no date".
- Text has runs of whitespace (tabs and line breaks included) inside it.
- Names mix in Latin letters that look like Cyrillic ones ("Mикробиолошки" with a Latin M).
- A number field meant for a company's ЕМБС or ЕДБ could hold a person's ЕМБГ (a Sole
  Trader, a natural person who bids). Such a value is never stored (ADR-0004).
"""

import hashlib
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

PORTAL_TIME_ZONE = ZoneInfo("Europe/Skopje")

_DATE_MS = re.compile(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# Dates before this are placeholders, such as .NET's DateTime.MinValue (year 1).
_EARLIEST_YEAR = 1900
_CENTS = Decimal("0.01")
# Latin letters that look like Cyrillic ones, as they turn up inside Cyrillic words (as in
# "AСУЦ" with a Latin A), and the Cyrillic letters they look like. Lower case, because
# names are case-folded first. API search folds names with the same letters.
LOOKALIKE_LATIN = "abcehjkmopstxy"
LOOKALIKE_CYRILLIC = "авсенјкморѕтху"
_LATIN_LOOKALIKES = str.maketrans(LOOKALIKE_LATIN, LOOKALIKE_CYRILLIC)
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
# A person's ЕМБГ: 13 digits, the first seven the date of birth as DDMMYYY. A company's
# 13-digit ЕДБ starts with 4 or 5, as no day of the month does.
_EMBG = re.compile(r"(?<!\d)(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])\d{9}(?!\d)")
_NUMBER_SEPARATORS = re.compile(r"[\s./-]")


def portal_datetime(value: object) -> datetime | None:
    """A date as the portal sends it, /Date(ms)/ or ISO, as an instant in UTC."""
    if not isinstance(value, str) or not value.strip():
        return None
    if match := _DATE_MS.fullmatch(value.strip()):
        moment = _EPOCH + timedelta(milliseconds=int(match.group(1)))
    else:
        try:
            moment = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    if moment.year < _EARLIEST_YEAR:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=PORTAL_TIME_ZONE)
    return moment.astimezone(UTC)


def portal_date(value: object) -> date | None:
    """A date as the portal sends it, as the calendar day it is in Skopje.

    The portal sends a day as its midnight in Skopje: /Date(1794438000000)/ is
    2026-11-11 23:00 UTC, the 12th of November.
    """
    moment = portal_datetime(value)
    return moment.astimezone(PORTAL_TIME_ZONE).date() if moment is not None else None


def money(value: object) -> Decimal | None:
    """An amount in denars, to the cent; None when the record gives none."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount.quantize(_CENTS) if amount.is_finite() else None


def text(value: object) -> str | None:
    """The text with its whitespace runs (tabs and line breaks included) made single spaces."""
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) or None


def whole_number(value: object) -> int | None:
    """A whole number as the record gives it: a JSON integer, or a string or a float that
    holds one ("3", 3.0). None for anything else: true and false, 3.5, "3 Lots"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def portal_id(value: object) -> UUID | None:
    """The portal's id for a record, a UUID; None when the record gives none."""
    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None


def json_object(value: object) -> dict[str, Any]:
    """A record's nested JSON object; empty when the record has none there."""
    return value if isinstance(value, dict) else {}


def registration_number(value: object) -> str | None:
    """A number field of a record (an ЕМБС, an ЕДБ, a foreign registration number) as text;
    None where it could be a person's ЕМБГ, which is never stored or used as a key."""
    number = str(value) if isinstance(value, int) and not isinstance(value, bool) else text(value)
    return None if number is None or could_be_embg(number) else number


def could_be_embg(value: object) -> bool:
    """Whether the value holds what could be a person's ЕМБГ: 13 digits, whatever spaces,
    dots, dashes or slashes are between them, whose first seven are a date (DDMMYYY)."""
    if isinstance(value, bool) or not isinstance(value, int | str):
        return False
    return _EMBG.search(_NUMBER_SEPARATORS.sub("", str(value))) is not None


def comparable_name(name: str) -> str:
    """Text for comparing names: one case, no punctuation, Cyrillic letters only in Cyrillic."""
    words = re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", name).casefold()).split()
    return " ".join(
        word.translate(_LATIN_LOOKALIKES) if _CYRILLIC.search(word) else word for word in words
    )


def buyer_key(name: str, address: str | None, city: str | None) -> str:
    """The Buyer's curated ID: a digest of its normalised name, address and city."""
    material = "\n".join(comparable_name(part or "") for part in (name, address, city))
    return "b-" + digest(material)


def digest(material: str) -> str:
    """A short, stable digest of the text, for keys built from names."""
    return hashlib.sha256(material.encode()).hexdigest()[:16]
