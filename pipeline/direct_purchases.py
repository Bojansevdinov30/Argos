"""The Direct Purchases list: its rows become Direct Purchases, and Contracts concluded under
framework agreements.

A Buyer reports quarterly, in one list (the concluded-contracts grid, asked with
ShowQuartalEvidenceContracts "1"), its Direct Purchases and the Contracts it concluded
under framework agreements. A Direct Purchase is a purchase below the threshold at which
the procurement law applies. The portal has no detail record for either: the row is the
whole record. From a row Argos reads:
- Id, the row's own id;
- the Buyer's name (ContractingInstitutionName). The row gives no address or city;
- the Supplier's ЕМБС (VendorMB, padded with spaces) and name (VendorName);
- the subject and the contract type (TypeOfContract);
- the day the contract was concluded (ContractDate) and when the Buyer reported it
  (DatePublished), both in Skopje time without an offset;
- the value with VAT (ContractPrice);
- for a Direct Purchase of special services, their category as the portal names it in
  English (ServiceCategoryName);
- for a Contract concluded under a framework agreement, the agreement's notice number
  (DecisionNumber) and the id of the agreement's Contract record (EntityId).

Nothing else is read. PersonInCharge repeats the Supplier's name in 720 of 721 rows, but
its name says it could hold a person, and it adds nothing.

Rules, from 721 live rows of December 2026 (the week of 1-7 December, and one probe):
- The list mixes three kinds of row (EvidenceItemType): purchases below the threshold
  (6: 436 rows, TypeOfProcedure 19), purchases of special services, which name their
  category (5: 15 rows, TypeOfProcedure 20), and Contracts concluded under framework
  agreements (4: 270 rows, TypeOfProcedure 1, 13 or 14 as for notices). The first two are
  Direct Purchases, and none of them has a notice number, an estimate, Offers or Lots.
  The third are neither Direct Purchases nor Tenders.
- A Contract concluded under a framework agreement is the row the portal links to a
  Contract record (`scraper.kinds.CONTRACT_DETAIL`): the framework agreement's, which
  `pipeline.contracts` reads. The row's EntityId is that record's id: so it was for each
  of the 4 rows whose record was in the snapshot log (3 of the backfill's and the
  recording's), each a framework agreement with the row's notice number. So a row is
  linked to the framework agreement's Contract by that id, once Argos has it. One
  agreement had 19 rows. The row's Buyer need not be the agreement's: one of the 4 rows
  was a school's, under another school's framework agreement.
- The Contracts list is at the same URL: a page's request says which list it is.
- ContractPrice is the value with VAT: in the Contracts list, the same grid and column, it
  is the Contract record's AssignedValue (with VAT) for all 529 Contracts. The row gives no
  value without VAT.
- TypeOfContract 1, 2 and 3 are goods, services and works, as the Contract records of 532
  rows of the same grid say (ProcurementType Стоки, Услуги, Работи).
- Buyers report late: rows published in December 2026 have contract dates back to January
  2025 (Direct Purchases) and January 2024 (Contracts under framework agreements). A row
  doesn't say which quarter's report it is in, so it counts in the quarter and year of its
  own date.
- The Buyer is known by its name alone. It is the Buyer that a Tender or Contract names by
  the same name (compared as `pipeline.reading.comparable_name` compares names), where
  exactly one does: 16 of the 25 Buyers of the Direct Purchases had a notice or Contract
  record in the backfill, each under one name. Otherwise it is a Buyer of its own, keyed
  by its name alone; a later run moves its rows to the Buyer of a notice or Contract record
  that names it. Never a guess between two Buyers of the same name. A Buyer that a Tender
  or Contract names keeps the name, address and category they give.
- The Supplier is the one with the row's ЕМБС, keyed as Contract records key Suppliers
  (`pipeline.parties`): with a Contract's Supplier or Bidder of the same ЕМБС it is one
  Supplier, the row's spelling one more alias, a Sole Trader by its name. 55 of the 451
  Direct Purchases give no 7-digit ЕМБС (54 none, one a 13-digit number): their Supplier
  may be a natural person, so its name is not kept and the row has no Supplier. All 270
  Contracts concluded under framework agreements gave one. A number that could be a
  person's ЕМБГ is never stored (`pipeline.reading.registration_number`).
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

from sqlalchemy import Connection, Table, exists, or_, select

from db.schema import buyer, call_off, contract, direct_purchase, supplier, tender
from pipeline.parties import Parties, Party, embs
from pipeline.reading import (
    buyer_key,
    comparable_name,
    json_object,
    money,
    portal_date,
    portal_datetime,
    portal_id,
    text,
    whole_number,
)
from pipeline.snapshots import asks_for_direct_purchases, request_bodies
from pipeline.writing import Row, insert_new, upsert
from scraper import snapshot_log
from scraper.kinds import CONTRACT_DETAIL, DIRECT_PURCHASES
from scraper.portal import SOURCE
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)

_PAGES = 500  # Pages whose requests are read together
_ROWS = 500  # Rows written together
_CONTRACT_TYPES = {1: "Goods", 2: "Services", 3: "Works"}  # By TypeOfContract


@dataclass(frozen=True)
class _Reported:
    """What the core tables need from one row: a Direct Purchase, or a Contract concluded
    under a framework agreement."""

    table: Table  # direct_purchase or call_off
    row: Row  # Its row in that table, but for buyer_id and framework_agreement_id
    buyer_name: str
    supplier: Party | None
    links_to: UUID | None = None  # For a call_off, the framework agreement's Contract record


@dataclass(frozen=True)
class _Buyers:
    """The Buyers that Tenders and Contracts name, by their names."""

    named: set[str]
    by_name: dict[str, set[str]]  # By the name as comparable_name compares names

    def key(self, name: str) -> str:
        """The one named Buyer of this name; else the key of a Buyer known by name alone."""
        found = self.by_name.get(comparable_name(name), set())
        return next(iter(found)) if len(found) == 1 else buyer_key(name, None, None)


def normalise_direct_purchases(connection: Connection, parties: Parties) -> None:
    """Write every row of the latest pages of the Direct Purchases list: a Direct Purchase
    into the direct_purchase table, a Contract concluded under a framework agreement into
    the call_off table. Each is linked to its Buyer and, by its ЕМБС, to its Supplier.

    Their Suppliers get a provisional row, which `Parties.write` brings up to date once
    every Contract record and every row of this list has been seen.
    """
    buyers = _named_buyers(connection)
    for page in _pages(connection):
        for batch in itertools.batched(_reported(page), _ROWS):
            for reported in batch:
                if reported.supplier is not None:
                    parties.see(
                        reported.supplier,
                        [],
                        published_at=reported.row["published_at"],
                        snapshot_id=page.id,
                    )
            _write(connection, batch, buyers, parties)


def _named_buyers(connection: Connection) -> _Buyers:
    by_name: defaultdict[str, set[str]] = defaultdict(set)
    for buyer_id, name in connection.execute(
        select(buyer.c.id, buyer.c.name).where(
            or_(
                exists().where(tender.c.buyer_id == buyer.c.id),
                exists().where(contract.c.buyer_id == buyer.c.id),
            )
        )
    ):
        by_name[comparable_name(name)].add(buyer_id)
    return _Buyers(named=set().union(*by_name.values()), by_name=dict(by_name))


def _pages(connection: Connection) -> Iterator[Snapshot]:
    """The latest pages of the Direct Purchases list, oldest first, without the pages of
    the Contracts list at the same URL."""
    snapshots = snapshot_log.current(connection, SOURCE, DIRECT_PURCHASES.list_url)
    for batch in itertools.batched(snapshots, _PAGES):
        requests = request_bodies(connection, batch)
        for page in batch:
            if asks_for_direct_purchases(requests[page.id]):
                yield page


def _reported(page: Snapshot) -> Iterator[_Reported]:
    """The rows on a page of the list, read."""
    try:
        rows = json_object(json.loads(page.content)).get("data")
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        _log.warning("Snapshot %d holds no page of the Direct Purchases list.", page.id)
        return
    for item in rows:
        reported = _read_row(json_object(item), page.id)
        if reported is None:
            _log.warning("Snapshot %d lists a row it can't read; skipped.", page.id)
            continue
        yield reported


def _write(
    connection: Connection, batch: tuple[_Reported, ...], buyers: _Buyers, parties: Parties
) -> None:
    """Write a batch of rows, the Buyers known by name alone that they name, and their
    Suppliers' provisional rows."""
    pairs = [
        ({**reported.row, "buyer_id": buyers.key(reported.buyer_name)}, reported)
        for reported in batch
    ]
    named_alone = [
        _known_by_name_alone(row["buyer_id"], reported.buyer_name)
        for row, reported in pairs
        if row["buyer_id"] not in buyers.named
    ]
    upsert(connection, buyer, named_alone, ["id"])
    keys = {reported.supplier.key for reported in batch if reported.supplier is not None}
    insert_new(connection, supplier, [parties.row(key) for key in sorted(keys)], ["id"])
    purchases = [row for row, reported in pairs if reported.table is direct_purchase]
    upsert(connection, direct_purchase, purchases, ["id"])
    agreements = _framework_agreements(connection, {reported.links_to for reported in batch})
    call_offs = [
        {**row, "framework_agreement_id": _linked(reported.links_to, agreements)}
        for row, reported in pairs
        if reported.table is call_off
    ]
    upsert(connection, call_off, call_offs, ["id"])


def _linked(record_id: UUID | None, agreements: set[UUID]) -> UUID | None:
    """The framework agreement's Contract, where Argos has that record."""
    return record_id if record_id in agreements else None


def _framework_agreements(connection: Connection, ids: set[UUID | None]) -> set[UUID]:
    """Those of these Contract records' ids that Argos has, as framework agreements."""
    return set(
        connection.scalars(
            select(contract.c.id).where(
                contract.c.id.in_([record_id for record_id in ids if record_id is not None]),
                contract.c.is_framework_agreement,
            )
        )
    )


def _known_by_name_alone(buyer_id: str, name: str) -> Row:
    """A Buyer's row from the list, which gives no address, city or category."""
    return {"id": buyer_id, "name": name, "address": None, "city": None, "category": None}


def _read_row(item: dict[str, object], snapshot_id: int) -> _Reported | None:
    """What the core tables need from a row, or None if it has none."""
    row_id = portal_id(item.get("Id"))
    buyer_name = text(item.get("ContractingInstitutionName"))
    if not (row_id and buyer_name):
        return None
    contract_type = whole_number(item.get("TypeOfContract"))
    supplier_party = _supplier(item)
    common = {
        "id": row_id,
        "supplier_id": supplier_party.key if supplier_party is not None else None,
        "subject": text(item.get("Subject")),
        "contract_type": _CONTRACT_TYPES.get(contract_type) if contract_type else None,
        "published_at": portal_datetime(item.get("DatePublished")),
        "value_with_vat": money(item.get("ContractPrice")),
        "snapshot_id": snapshot_id,
    }
    day = portal_date(item.get("ContractDate"))
    if CONTRACT_DETAIL.applies(item):
        return _Reported(
            table=call_off,
            row={**common, "notice_number": text(item.get("DecisionNumber")), "signed_on": day},
            buyer_name=buyer_name,
            supplier=supplier_party,
            links_to=portal_id(item.get("EntityId")),
        )
    return _Reported(
        table=direct_purchase,
        row={
            **common,
            "service_category": text(item.get("ServiceCategoryName")),
            "purchased_on": day,
        },
        buyer_name=buyer_name,
        supplier=supplier_party,
    )


def _supplier(item: dict[str, object]) -> Party | None:
    """The Supplier, where the row gives its ЕМБС: its name, and nothing else."""
    key, name = embs(item.get("VendorMB")), text(item.get("VendorName"))
    return Party(key, name) if key and name else None
