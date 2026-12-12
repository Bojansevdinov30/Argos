"""Annexes: Annex records become Annexes, each linked to the Contract it changes.

An Annex record is the portal's notification of a change to a concluded contract (its
dossie-accp-change-contract page). It is the changed Contract's record with the change
laid over it. From it Argos reads:
- AccpId, the Annex's own id, and Id, the id of the Contract's record: the Contract it
  changes;
- the value before and after the Annex, with VAT: Information.AcppChangeOldAssignedValue
  and Information.AssignedValue;
- whether it changes the duration (HasAgreementDurationChanges), and the duration it
  sets (OtherDetails, read by `pipeline.durations`);
- its legal grounds (AccpChangeReasons[].AccpChangeReason: the portal's code, Id, and
  the ground in the law's words, ReasonText) and the Buyer's reason
  (AccpChangeAdditionalReason);
- when it was published: Information.DeliveryDate, which is the annexes list's
  AnnouncementDate for it. The record's own AnnouncementDate is the Contract's.

Everything else in the record is the Contract's, which its Contract record gives
already. Contact persons, phones, e-mail addresses, Bidders and Beneficial Owners in it
are never read (ADR-0004).

Rules, from 36 live records of December 2026:
- The old value is the value before this Annex, which an earlier Annex may have set:
  the third Annex of notice 10929/2023 goes from 501,235,281.16 to 506,849,253.88, after
  the first two had raised the Contract's 495,383,129.22. The increase is the new value's
  difference from the old one, in percent of the old one. The record's DifferenceInValue
  is no help: it drops the sign (12621/2025's value fell by 0.03, and it says 0.03).
- The duration change is measured only for an Annex that says it changes the duration
  (HasAgreementDurationChanges), against the Contract's duration as signed, not an
  earlier Annex's, and only where it can't mislead (see `pipeline.durations`). A
  value-only Annex that repeats the Contract's end date changes no duration.
- An Annex is linked to its Contract once Argos has that Contract's record. Until then
  it is kept, unlinked, and the next run links it.
"""

import itertools
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Connection, select

from db.schema import annex, contract
from pipeline import durations
from pipeline.durations import Duration
from pipeline.reading import json_object, money, portal_datetime, portal_id, text, whole_number
from pipeline.writing import Row, upsert
from scraper import snapshot_log
from scraper.kinds import ANNEX_DETAIL
from scraper.portal import BASE_URL, SOURCE
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)

_BATCH = 200  # Records written together
_PERCENT = Decimal("0.01")


@dataclass(frozen=True)
class _Annex:
    """What the annex table needs from one Annex record."""

    row: Row  # All but contract_id and the duration change, which need the Contract
    contract_id: UUID  # The Contract's record, which Argos may not have
    duration: Duration


def normalise_annexes(connection: Connection) -> None:
    """Write the latest snapshot of every Annex record into the annex table."""
    snapshots = snapshot_log.current(connection, SOURCE, ANNEX_DETAIL.url)
    for batch in itertools.batched(snapshots, _BATCH):
        records = list(_readable(batch))
        signed = _signed_durations(connection, {record.contract_id for record in records})
        upsert(connection, annex, [_row(record, signed) for record in records], ["id"])


def annex_page(annex_id: UUID) -> str:
    """The Annex's page on the portal, as the portal's own pages link to it."""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie-accp-change-contract/{annex_id}"


def _readable(snapshots: tuple[Snapshot, ...]) -> Iterator[_Annex]:
    for snapshot in snapshots:
        record = _read_annex(snapshot)
        if record is None:
            _log.warning(
                "Snapshot %d holds no readable Annex; its Annex is unchanged.", snapshot.id
            )
            continue
        yield record


def _signed_durations(connection: Connection, contract_ids: set[UUID]) -> dict[UUID, Duration]:
    """The duration as signed of each of these Contracts that Argos has."""
    rows = connection.execute(
        select(
            contract.c.id,
            contract.c.duration_months,
            contract.c.duration_days,
            contract.c.starts_on,
            contract.c.ends_on,
        ).where(contract.c.id.in_(contract_ids))
    )
    return {row.id: Duration.of_row(row) for row in rows}


def _row(record: _Annex, signed: dict[UUID, Duration]) -> Row:
    """The Annex's row, linked to its Contract where Argos has it, with the change in
    duration where the Annex says it changes the duration."""
    duration_as_signed = signed.get(record.contract_id)
    change = (
        durations.change(duration_as_signed, record.duration)
        if duration_as_signed is not None and record.row["changes_duration"]
        else durations.Change()
    )
    return {
        **record.row,
        "contract_id": record.contract_id if duration_as_signed is not None else None,
        "duration_change_months": change.months,
        "duration_change_days": change.days,
    }


def _read_annex(snapshot: Snapshot) -> _Annex | None:
    """What the annex table needs from an Annex record, or None if it has none."""
    try:
        record = json.loads(snapshot.content)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    annex_id = portal_id(record.get("AccpId"))
    contract_id = portal_id(record.get("Id"))
    notice_number = text(record.get("DecisionNumber"))
    if not (annex_id and contract_id and notice_number):
        return None

    information = json_object(record.get("Information"))
    old_value = money(information.get("AcppChangeOldAssignedValue"))
    new_value = money(information.get("AssignedValue"))
    duration = durations.duration(record.get("OtherDetails"))
    grounds = _legal_grounds(record.get("AccpChangeReasons"))
    return _Annex(
        row={
            "id": annex_id,
            "notice_number": notice_number,
            "published_at": portal_datetime(information.get("DeliveryDate")),
            "old_value_with_vat": old_value,
            "new_value_with_vat": new_value,
            "value_increase_percent": _increase(old_value, new_value),
            "changes_duration": bool(record.get("HasAgreementDurationChanges")),
            **duration.columns(),
            "legal_ground_codes": [code for code, _ in grounds],
            "legal_grounds": [ground for _, ground in grounds],
            "reason": text(record.get("AccpChangeAdditionalReason")),
            "portal_url": annex_page(annex_id),
            "snapshot_id": snapshot.id,
        },
        contract_id=contract_id,
        duration=duration,
    )


def _increase(old: Decimal | None, new: Decimal | None) -> Decimal | None:
    """How much the new value is above the old one, in percent of the old one."""
    if old is None or new is None or old <= 0:
        return None
    return ((new - old) / old * 100).quantize(_PERCENT)


def _legal_grounds(reasons: object) -> list[tuple[int, str]]:
    """The legal grounds the Annex names, each with the portal's code, in its order."""
    grounds: list[tuple[int, int, str]] = []  # Order, code, ground
    for item in reasons if isinstance(reasons, list) else []:
        reason = json_object(json_object(item).get("AccpChangeReason"))
        code, ground = whole_number(reason.get("Id")), text(reason.get("ReasonText"))
        if code is not None and ground:
            order = whole_number(reason.get("OrderNumber"))
            grounds.append((code if order is None else order, code, ground))
    return [(code, ground) for _, code, ground in sorted(grounds)]
