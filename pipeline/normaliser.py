"""The normaliser: snapshots of notices become Buyers, Tenders and Lots.

It reads the latest snapshot of every notice's detail record and writes what the
record says into the core tables, so running it again on the same snapshots leaves
them as they were. Contact persons, phones and e-mail addresses are never read
(ADR-0004): they stay in the raw snapshots only.

Data quirks handled here:
- Dates come as /Date(ms)/ or as ISO strings, the latter in Skopje time when they
  carry no offset. .NET's DateTime.MinValue stands for "no date".
- The estimate is kept only when the Buyer published it, as the portal shows it.
- An undivided Tender has exactly one Lot, with the Tender's subject.

The core tables follow the latest snapshots alone: a Buyer that no Tender names any
more is removed. (When other tables come to name Buyers, that clean-up must widen;
until then their foreign keys make it fail loudly rather than remove a Buyer in use.)
"""

import hashlib
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, Table, delete, exists, tuple_
from sqlalchemy.dialects.postgresql import insert

from db.schema import buyer, lot, tender
from scraper import snapshot_log
from scraper.kinds import NOTICE_DETAIL
from scraper.portal import SOURCE, notice_page
from scraper.snapshot_log import Snapshot

PORTAL_TIME_ZONE = ZoneInfo("Europe/Skopje")

_log = logging.getLogger(__name__)

_DATE_MS = re.compile(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# Dates before this are placeholders, such as .NET's DateTime.MinValue (year 1).
_EARLIEST_YEAR = 1900
_CENTS = Decimal("0.01")
# Latin letters that look like Cyrillic ones, as they turn up inside Cyrillic words
# ("Mикробиолошки" with a Latin M). Lower case, because names are case-folded first.
_LATIN_LOOKALIKES = str.maketrans("abcehjkmopstxy", "авсенјкморѕтху")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")


@dataclass(frozen=True)
class _Notice:
    buyer: dict[str, Any]
    tender: dict[str, Any]
    lots: list[dict[str, Any]]


def normalise(connection: Connection) -> None:
    """Write the latest snapshot of every notice into the Buyer, Tender and Lot tables."""
    for snapshot in snapshot_log.current(connection, SOURCE, NOTICE_DETAIL.url):
        notice = _read_notice(snapshot)
        if notice is None:
            _log.warning(
                "Snapshot %d holds no readable notice; its Tender is unchanged.", snapshot.id
            )
            continue
        _upsert(connection, buyer, notice.buyer, ["id"])
        _upsert(connection, tender, notice.tender, ["id"])
        numbers = [row["number"] for row in notice.lots]
        connection.execute(
            delete(lot).where(lot.c.tender_id == notice.tender["id"], lot.c.number.not_in(numbers))
        )
        for row in notice.lots:
            _upsert(connection, lot, row, ["tender_id", "number"])
    connection.execute(delete(buyer).where(~exists().where(tender.c.buyer_id == buyer.c.id)))


def _read_notice(snapshot: Snapshot) -> _Notice | None:
    """What the core tables need from a notice's detail record, or None if it has none."""
    try:
        record = json.loads(snapshot.content)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    contact = record.get("ContactDetails") or {}
    subject = record.get("ContractSubject") or {}
    entity_id = record.get("Id")
    notice_number = _text(record.get("DecisionNumber"))
    buyer_name = _text(contact.get("ContractingInstitutionName"))
    tender_subject = _text(subject.get("Subject"))
    procedure_type = _text(record.get("ProcedureType"))
    if not (entity_id and notice_number and buyer_name and tender_subject and procedure_type):
        return None

    address = _text(contact.get("ContractingInstitutionAddress"))
    city = _text(contact.get("ContractingInstitutionCity"))
    buyer_id = buyer_key(buyer_name, address, city)
    tender_id = UUID(str(entity_id))
    is_divided = bool(subject.get("IsDividable"))
    administrative = record.get("AdministrativeInformations") or {}
    procedure = record.get("Procedure") or {}
    procedure_type_id = record.get("TypeOfProcedureId")

    return _Notice(
        buyer={
            "id": buyer_id,
            "name": buyer_name,
            "address": address,
            "city": city,
            "category": _text(contact.get("ContractingInstitutionCategory")),
        },
        tender={
            "id": tender_id,
            "notice_number": notice_number,
            "buyer_id": buyer_id,
            "subject": tender_subject,
            "procedure_type": procedure_type,
            "contract_type": _text(subject.get("ProcureType")),
            "cpv_codes": _cpv_codes(subject.get("Nomenclatures") or {}),
            "estimated_value": _published_estimate(record, subject),
            "published_at": portal_datetime(administrative.get("AnnouncementDate")),
            "bid_deadline": portal_datetime(administrative.get("SubmitBidToDate")),
            "is_divided": is_divided,
            "has_e_auction": bool(procedure.get("UseElectronicAuction")),
            "is_framework_agreement": bool(subject.get("IsFrameworkAgreement")),
            "portal_url": notice_page(
                str(entity_id), int(procedure_type_id) if procedure_type_id else None
            ),
            "snapshot_id": snapshot.id,
        },
        lots=_lots(tender_id, tender_subject, subject.get("EntityLots") if is_divided else None),
    )


def buyer_key(name: str, address: str | None, city: str | None) -> str:
    """The Buyer's curated ID: a digest of its normalised name, address and city."""
    material = "\n".join(_comparable_name(part or "") for part in (name, address, city))
    return "b-" + hashlib.sha256(material.encode()).hexdigest()[:16]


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


def _lots(tender_id: UUID, tender_subject: str, entity_lots: Any) -> list[dict[str, Any]]:
    """The Tender's Lots; one with the Tender's subject when it lists none of its own."""
    lots: dict[int, dict[str, Any]] = {}
    for entity_lot in entity_lots or []:
        if isinstance(entity_lot, dict) and entity_lot.get("Number") is not None:
            number = int(entity_lot["Number"])
            lot_subject = _text(entity_lot.get("LotSubject")) or tender_subject
            lots[number] = {"tender_id": tender_id, "number": number, "subject": lot_subject}
    return list(lots.values()) or [{"tender_id": tender_id, "number": 1, "subject": tender_subject}]


def _cpv_codes(nomenclatures: dict[str, Any]) -> list[str]:
    codes: dict[str, None] = {}
    for group in ("PrimaryMainNomenclatures", "PrimaryAdditionalNomenclatures"):
        for item in nomenclatures.get(group) or []:
            if isinstance(item, dict) and (code := _text(item.get("Code"))):
                codes[code] = None
    return list(codes)


def _published_estimate(record: dict[str, Any], subject: dict[str, Any]) -> Decimal | None:
    """The estimate, only when the portal shows it: the Buyer may choose not to publish it."""
    value = subject.get("EstimatedValue")
    if not record.get("ShowEstimatedValueInAnnouncement") or value is None:
        return None
    return Decimal(str(value)).quantize(_CENTS)


def _text(value: object) -> str | None:
    """The text with its whitespace runs (tabs and line breaks included) made single spaces."""
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) or None


def _comparable_name(text: str) -> str:
    """Text for comparing names: one case, no punctuation, Cyrillic letters only in Cyrillic."""
    words = re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text).casefold()).split()
    return " ".join(
        word.translate(_LATIN_LOOKALIKES) if _CYRILLIC.search(word) else word for word in words
    )


def _upsert(connection: Connection, table: Table, row: dict[str, Any], keys: list[str]) -> None:
    """Insert the row, or update the existing one only where something differs."""
    statement = insert(table).values(row)
    changing = [column for column in row if column not in keys]
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=keys,
            set_={column: statement.excluded[column] for column in changing},
            where=tuple_(*(table.c[column] for column in changing)).is_distinct_from(
                tuple_(*(statement.excluded[column] for column in changing))
            ),
        )
    )
