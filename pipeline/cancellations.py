"""Cancellations: the rows of the cancellations list become cancellations of Tenders.

The portal has no detail record for a cancellation: the row of its cancellations list is
the whole record. From a row Argos reads:
- Id, the cancellation's own id (its page is dossie-cancelation/<Id>, as notices link to
  it), EntityId, the id of the cancelled Tender's notice, and ProcessNumber, its notice
  number;
- when it was published: DateForAnnouncement, in Skopje time without an offset;
- the reason: the portal's code for it (InformationForReasonForCancellationId) and the
  reason in the law's words (InformationForReasonForCancellation), with the Buyer's
  explanation where it gave one (TenderDocumentationOmissionsReason);
- whether only some of the Tender's Lots are cancelled: CancellationOfParts.

Rules, from 126 live rows of December 2026:
- A row says that some Lots are cancelled (30 of 126), never which. The Tender's other
  Lots go on, so such a Tender is not cancelled as a whole.
- TypeOfCancellation is no type of cancellation: it is always the Tender's procedure
  type (TypeOfProcedure). It is not read. Neither is IsComplained, whether the
  cancellation was appealed: appeals are kept for the validation label alone, and never
  feed a Risk Indicator (ADR-0003).
- The reason codes seen: 16, no offer or no acceptable one (85 rows); 17, flaws in the
  tender documentation (18); 10, cancelled by the State Appeals Commission (10); 6,
  offers above the budget (8); 11, the chosen Bidder withdrew (2); 15, too few
  candidates (1). Code 10 is an appeal outcome: it is part of the appeals validation
  label (ADR-0003) and must never feed a Risk Indicator.
- EntityId is the id of the cancelled Tender's notice, which is the Tender's id in Argos:
  notice 21453/2026's cancellation f96140b3 has the notice's Id as its EntityId, and the
  notice links to the cancellation's page (dossie-cancelation/f96140b3) in its
  CancellationDocuments. A cancellation is linked to that Tender; where Argos has no
  Tender with that id, to the one Tender with its notice number, as Contracts are linked.
  Until Argos has the Tender it is kept, unlinked, and a later run links it.
- A row is never removed. The list goes newest first, so its pages shift as rows are
  added, and a row gone from a page has most likely moved to the next one. A row on
  several pages is read from the latest.
"""

import itertools
import json
import logging
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Connection, select

from db.schema import cancellation, tender
from pipeline.reading import json_object, portal_datetime, portal_id, text, whole_number
from pipeline.writing import Row, upsert
from scraper import snapshot_log
from scraper.kinds import CANCELLATIONS
from scraper.portal import BASE_URL, SOURCE
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)

_BATCH = 500  # Rows written together


@dataclass(frozen=True)
class _Tenders:
    """The Tenders Argos has of some rows: by the rows' notice ids, and by their notice
    numbers where exactly one Tender has the number."""

    ids: set[UUID]
    by_notice_number: dict[str, UUID]


def normalise_cancellations(connection: Connection) -> None:
    """Write every row of the latest pages of the cancellations list into the
    cancellation table, each linked to its Tender where Argos has it."""
    for snapshot in snapshot_log.current(connection, SOURCE, CANCELLATIONS.list_url):
        for batch in itertools.batched(_rows(snapshot), _BATCH):
            tenders = _tenders(connection, batch)
            upsert(connection, cancellation, [_linked(row, tenders) for row in batch], ["id"])


def cancellation_page(cancellation_id: UUID) -> str:
    """The cancellation's page on the portal, as the portal's own pages link to it."""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie-cancelation/{cancellation_id}"


def _rows(snapshot: Snapshot) -> Iterator[Row]:
    """The rows of a page of the list that the cancellation table can take."""
    try:
        page = json_object(json.loads(snapshot.content))
    except ValueError:
        page = {}
    rows = page.get("data")
    if not isinstance(rows, list):
        _log.warning("Snapshot %d holds no page of the cancellations list.", snapshot.id)
        return
    for item in rows:
        row = _read_row(json_object(item), snapshot.id)
        if row is None:
            _log.warning("Snapshot %d lists a cancellation it can't read; skipped.", snapshot.id)
            continue
        yield row


def _tenders(connection: Connection, rows: tuple[Row, ...]) -> _Tenders:
    """The Tenders Argos has of these rows."""
    ids = set(
        connection.scalars(
            select(tender.c.id).where(tender.c.id.in_({row["tender_id"] for row in rows}))
        )
    )
    numbered: defaultdict[str, list[UUID]] = defaultdict(list)
    for notice_number, tender_id in connection.execute(
        select(tender.c.notice_number, tender.c.id).where(
            tender.c.notice_number.in_({row["notice_number"] for row in rows})
        )
    ):
        numbered[notice_number].append(tender_id)
    return _Tenders(
        ids=ids,
        by_notice_number={
            number: found[0] for number, found in numbered.items() if len(found) == 1
        },
    )


def _linked(row: Row, tenders: _Tenders) -> Row:
    """The row, linked to the Tender of its notice id; else to the one Tender with its notice
    number; else to none."""
    notice_id = row["tender_id"]
    tender_id = (
        notice_id
        if notice_id in tenders.ids
        else tenders.by_notice_number.get(row["notice_number"])
    )
    return {**row, "tender_id": tender_id}


def _read_row(item: dict[str, object], snapshot_id: int) -> Row | None:
    """What the cancellation table needs from a row, or None if it has none.

    tender_id is the notice's id, which `_linked` keeps only where Argos has that Tender.
    """
    cancellation_id = portal_id(item.get("Id"))
    notice_number = text(item.get("ProcessNumber"))
    if not (cancellation_id and notice_number):
        return None
    return {
        "id": cancellation_id,
        "tender_id": portal_id(item.get("EntityId")),
        "notice_number": notice_number,
        "published_at": portal_datetime(item.get("DateForAnnouncement")),
        "reason_code": whole_number(item.get("InformationForReasonForCancellationId")),
        "reason": text(item.get("InformationForReasonForCancellation")),
        "explanation": text(item.get("TenderDocumentationOmissionsReason")),
        "cancels_some_lots": item.get("CancellationOfParts") is True,
        "portal_url": cancellation_page(cancellation_id),
        "snapshot_id": snapshot_id,
    }
