"""Realized Contracts: a Buyer's reports of how far its Contracts were realized and paid.

A realized-Contract record is the portal's notification of a realized contract (its
dossie-realized-contract page). Argos asks for it by the report's portal id, the id its
page has and Contract records link to; the record's own Id is another one. From the
record Argos reads:
- DecisionNumber, the Tender's notice number;
- what can tell its Contract when no Contract record links to it: the Lots it covers
  (Lots[].Number; none for an undivided Tender) and the Supplier's name (VendorName);
- the Contract's value as the record gives it (AssignedPrice), the realized and paid
  amounts (RealizedPrice and RealizedPaidPrice), and how far it was realized
  (ContractRealizationType: "Целосно", in full; "Делумно", in part; "Не реализиран",
  not realized);
- when it was published: AnnouncementDate.

Contact persons, phones and e-mail addresses, of the Buyer and of a group of Buyers,
are never read (ADR-0004). The record gives no number for the Supplier, so it adds no
Supplier: it only reports on a Contract.

Rules, from 498 live records and 529 Contract records of December 2026:
- The report's portal id is in the request for it, not in the record: notice 18741/2026's
  report is badc49a1 (its record's Id is aba942f8), and the Contract record ad82ff5d links
  to it in NoificationRealizedContractsLinks (sic), as dossie-realized-contract/badc49a1.
- A report is linked to the one Contract whose record links to it. A Contract record
  fetched before its report was published links to none (only 3 of the 529 linked to
  one), so a report that no Contract record links to is linked to the one Contract with
  its notice number, the same Lots (where it lists any) and a Supplier of the same name,
  compared as `pipeline.reading.comparable_name` compares names. For the 3 linked pairs
  that match finds the same Contract. Where no Contract fits, or more than one, the
  report is not linked: never a guess. It is kept all the same, and a later run links it.
  `linked_by` says which way a report was linked.
- The amounts are with VAT, as the Contract's value is: AssignedPrice is the Contract
  record's AssignedValue, after any Annexes (16774/2025's report says 1,199,999.82, the
  value its Annex set), and RealizationPercent is the realized amount's share of it.
- The amounts are kept as the Buyer reported them. 109 records report 0 paid of an amount
  realized; for one not realized, 0 is what was realized and paid.
- A record without a notice number (2 of 498) is left out.
"""

import itertools
import json
import logging
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import Connection, select

from db.schema import award, contract, realized_contract, snapshot, supplier_alias
from pipeline.reading import (
    comparable_name,
    json_object,
    money,
    portal_datetime,
    portal_id,
    text,
    whole_number,
)
from pipeline.writing import Row, upsert
from scraper import snapshot_log
from scraper.kinds import REALIZED_CONTRACT_DETAIL
from scraper.portal import BASE_URL, SOURCE
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)

_BATCH = 200  # Records written together
# How far the Contract was realized, as the record words it.
_EXTENTS = {
    comparable_name("Целосно"): "full",
    comparable_name("Делумно"): "partial",
    comparable_name("Не реализиран"): "not_realized",
}
# A Contract record's link to a report, e.g. PublicAccess/home.aspx#/dossie-realized-contract/<id>
_REPORT_LINK = re.compile(r"dossie-realized-contract/([0-9a-fA-F-]{36})")
# How a report was linked to its Contract (the realized_contract.linked_by column).
CONTRACT_RECORD = "contract_record"
NOTICE_LOTS_SUPPLIER = "notice_lots_supplier"


@dataclass(frozen=True)
class _Report:
    """What the realized_contract table needs from one record."""

    row: Row  # All but contract_id and linked_by, which come from the Contracts Argos has

    @property
    def id(self) -> UUID:
        report_id: UUID = self.row["id"]
        return report_id

    @property
    def notice_number(self) -> str:
        notice_number: str = self.row["notice_number"]
        return notice_number

    @property
    def lots(self) -> frozenset[int]:
        return frozenset(self.row["lot_numbers"])

    @property
    def supplier(self) -> str | None:
        name: str | None = self.row["supplier_name"]
        return comparable_name(name) if name else None


@dataclass
class _Candidate:
    """A Contract a report could be on: its Lots and its Supplier's names."""

    lots: set[int] = field(default_factory=set)
    names: set[str] = field(default_factory=set)  # Compared as comparable_name compares


def normalise_realized_contracts(connection: Connection) -> None:
    """Write the latest snapshot of every realized-Contract record into the
    realized_contract table, each linked to its Contract where Argos has it."""
    snapshots = snapshot_log.current(connection, SOURCE, REALIZED_CONTRACT_DETAIL.url)
    for batch in itertools.batched(snapshots, _BATCH):
        reports = list(_readable(batch, _requested_ids(connection, batch)))
        linking = _linking_contracts(connection, {report.id for report in reports})
        candidates = _candidates(connection, {report.notice_number for report in reports})
        rows = [
            _linked(report, linking.get(report.id, []), candidates[report.notice_number])
            for report in reports
        ]
        upsert(connection, realized_contract, rows, ["id"])


def linked_reports(links: object) -> list[UUID]:
    """The portal ids of the reports a Contract record's NoificationRealizedContractsLinks
    link to, in its order."""
    ids: dict[UUID, None] = {}
    for item in links if isinstance(links, list) else []:
        url = text(json_object(item).get("DocumentUrl")) or ""
        if (match := _REPORT_LINK.search(url)) and (report_id := portal_id(match.group(1))):
            ids[report_id] = None
    return list(ids)


def report_page(report_id: UUID) -> str:
    """The report's page on the portal, as Contract records link to it."""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie-realized-contract/{report_id}"


def _requested_ids(connection: Connection, snapshots: tuple[Snapshot, ...]) -> dict[int, UUID]:
    """The report each snapshot answers, by its portal id, as the request for it names it.

    The record itself doesn't hold that id, and the snapshot log's reader gives the
    content alone, so the requests are read from the log here."""
    requests = connection.execute(
        select(snapshot.c.id, snapshot.c.request_body).where(
            snapshot.c.id.in_([entry.id for entry in snapshots])
        )
    )
    ids: dict[int, UUID] = {}
    for snapshot_id, request_body in requests:
        try:
            request = json_object(json.loads(request_body))
        except ValueError:
            continue
        if report_id := portal_id(request.get(REALIZED_CONTRACT_DETAIL.key)):
            ids[snapshot_id] = report_id
    return ids


def _readable(snapshots: tuple[Snapshot, ...], report_ids: dict[int, UUID]) -> Iterator[_Report]:
    for entry in snapshots:
        report_id = report_ids.get(entry.id)
        report = _read_report(entry, report_id) if report_id else None
        if report is None:
            _log.warning(
                "Snapshot %d holds no readable realized Contract; its report is unchanged.",
                entry.id,
            )
            continue
        yield report


def _linking_contracts(connection: Connection, report_ids: set[UUID]) -> dict[UUID, list[UUID]]:
    """The Contracts whose records link to each of these reports."""
    linking: defaultdict[UUID, list[UUID]] = defaultdict(list)
    if not report_ids:
        return linking
    for contract_id, linked in connection.execute(
        select(contract.c.id, contract.c.realization_report_ids).where(
            contract.c.realization_report_ids.overlap(list(report_ids))
        )
    ):
        for report_id in set(linked) & report_ids:
            linking[report_id].append(contract_id)
    return linking


def _candidates(
    connection: Connection, notice_numbers: set[str]
) -> defaultdict[str, dict[UUID, _Candidate]]:
    """The Contracts of these notices, with their Lots and their Suppliers' names."""
    candidates: defaultdict[str, dict[UUID, _Candidate]] = defaultdict(dict)
    of_notices = contract.c.notice_number.in_(notice_numbers)
    for notice_number, contract_id, lot_number in connection.execute(
        select(contract.c.notice_number, contract.c.id, award.c.lot_number)
        .join(award, award.c.contract_id == contract.c.id)
        .where(of_notices)
    ):
        candidates[notice_number].setdefault(contract_id, _Candidate()).lots.add(lot_number)
    for notice_number, contract_id, name in connection.execute(
        select(contract.c.notice_number, contract.c.id, supplier_alias.c.name)
        .join(supplier_alias, supplier_alias.c.supplier_id == contract.c.supplier_id)
        .where(of_notices)
    ):
        candidates[notice_number].setdefault(contract_id, _Candidate()).names.add(
            comparable_name(name)
        )
    return candidates


def _linked(report: _Report, linking: list[UUID], candidates: dict[UUID, _Candidate]) -> Row:
    """The report's row, linked to the one Contract whose record links to it; else, where no
    Contract record links to it, to the one that `_matching` finds; else to none."""
    if linking:
        contract_id = linking[0] if len(linking) == 1 else None
        return _row(report, contract_id, CONTRACT_RECORD)
    return _row(report, _matching(report, candidates), NOTICE_LOTS_SUPPLIER)


def _row(report: _Report, contract_id: UUID | None, linked_by: str) -> Row:
    return {
        **report.row,
        "contract_id": contract_id,
        "linked_by": linked_by if contract_id is not None else None,
    }


def _matching(report: _Report, candidates: dict[UUID, _Candidate]) -> UUID | None:
    """The one Contract of the report's notice for its Lots (where it lists any) whose
    Supplier has its Supplier's name (where it gives one); None unless exactly one fits."""
    fitting = [
        contract_id
        for contract_id, candidate in candidates.items()
        if (not report.lots or candidate.lots == report.lots)
        and (report.supplier is None or report.supplier in candidate.names)
    ]
    return fitting[0] if len(fitting) == 1 else None


def _read_report(entry: Snapshot, report_id: UUID) -> _Report | None:
    """What the realized_contract table needs from a record, or None if it has none."""
    try:
        record = json.loads(entry.content)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    notice_number = text(record.get("DecisionNumber"))
    if not notice_number:
        return None
    extent = text(record.get("ContractRealizationType"))
    return _Report(
        {
            "id": report_id,
            "notice_number": notice_number,
            "supplier_name": text(record.get("VendorName")),
            "lot_numbers": _lot_numbers(record.get("Lots")),
            "contract_value_with_vat": money(record.get("AssignedPrice")),
            "realized_value_with_vat": money(record.get("RealizedPrice")),
            "paid_value_with_vat": money(record.get("RealizedPaidPrice")),
            "extent": _EXTENTS.get(comparable_name(extent or "")),
            "published_at": portal_datetime(record.get("AnnouncementDate")),
            "portal_url": report_page(report_id),
            "snapshot_id": entry.id,
        }
    )


def _lot_numbers(lots: object) -> list[int]:
    """The numbers of the Lots a record covers, smallest first; none for an undivided Tender.
    Read as Contract records' Lots are (`pipeline.reading.whole_number`)."""
    if not isinstance(lots, list):
        return []
    numbers = {whole_number(json_object(item).get("Number")) for item in lots}
    return sorted(number for number in numbers if number is not None)
