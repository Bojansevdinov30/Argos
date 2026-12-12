"""Notices: the detail records of notices become Buyers, Tenders and Lots.

It reads the latest snapshot of every notice's detail record and writes what the record
says. Contact persons, phones and e-mail addresses are never read (ADR-0004): they stay
in the raw snapshots only.

Data quirks handled here (dates, texts and names: see pipeline/reading.py):
- The estimate is kept only when the Buyer published it, as the portal shows it.
- An undivided Tender has exactly one Lot, with the Tender's subject.
"""

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Connection

from db.schema import buyer, lot, tender
from pipeline.reading import buyer_key, money, portal_datetime, text
from pipeline.writing import replace, upsert
from scraper import snapshot_log
from scraper.kinds import NOTICE_DETAIL
from scraper.portal import SOURCE, notice_page
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Notice:
    buyer: dict[str, Any]
    tender: dict[str, Any]
    lots: list[dict[str, Any]]


def normalise_notices(connection: Connection) -> None:
    """Write the latest snapshot of every notice into the Buyer, Tender and Lot tables."""
    for snapshot in snapshot_log.current(connection, SOURCE, NOTICE_DETAIL.url):
        notice = _read_notice(snapshot)
        if notice is None:
            _log.warning(
                "Snapshot %d holds no readable notice; its Tender is unchanged.", snapshot.id
            )
            continue
        upsert(connection, buyer, [notice.buyer], ["id"])
        upsert(connection, tender, [notice.tender], ["id"])
        replace(
            connection,
            lot,
            notice.lots,
            ["tender_id", "number"],
            within=lot.c.tender_id == notice.tender["id"],
        )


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
    notice_number = text(record.get("DecisionNumber"))
    buyer_name = text(contact.get("ContractingInstitutionName"))
    tender_subject = text(subject.get("Subject"))
    procedure_type = text(record.get("ProcedureType"))
    if not (entity_id and notice_number and buyer_name and tender_subject and procedure_type):
        return None

    address = text(contact.get("ContractingInstitutionAddress"))
    city = text(contact.get("ContractingInstitutionCity"))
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
            "category": text(contact.get("ContractingInstitutionCategory")),
        },
        tender={
            "id": tender_id,
            "notice_number": notice_number,
            "buyer_id": buyer_id,
            "subject": tender_subject,
            "procedure_type": procedure_type,
            "contract_type": text(subject.get("ProcureType")),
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


def _lots(tender_id: UUID, tender_subject: str, entity_lots: Any) -> list[dict[str, Any]]:
    """The Tender's Lots; one with the Tender's subject when it lists none of its own."""
    lots: dict[int, dict[str, Any]] = {}
    for entity_lot in entity_lots or []:
        if isinstance(entity_lot, dict) and entity_lot.get("Number") is not None:
            number = int(entity_lot["Number"])
            lot_subject = text(entity_lot.get("LotSubject")) or tender_subject
            lots[number] = {"tender_id": tender_id, "number": number, "subject": lot_subject}
    return list(lots.values()) or [{"tender_id": tender_id, "number": 1, "subject": tender_subject}]


def _cpv_codes(nomenclatures: dict[str, Any]) -> list[str]:
    codes: dict[str, None] = {}
    for group in ("PrimaryMainNomenclatures", "PrimaryAdditionalNomenclatures"):
        for item in nomenclatures.get(group) or []:
            if isinstance(item, dict) and (code := text(item.get("Code"))):
                codes[code] = None
    return list(codes)


def _published_estimate(record: dict[str, Any], subject: dict[str, Any]) -> Decimal | None:
    """The estimate, only when the portal shows it: the Buyer may choose not to publish it."""
    if not record.get("ShowEstimatedValueInAnnouncement"):
        return None
    return money(subject.get("EstimatedValue"))
