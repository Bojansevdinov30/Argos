"""Contracts: Contract records become Suppliers, Contracts, Awards, Bidders and Offers.

A Contract record is the portal's notification of a concluded contract (its dossie-acpp
page; the framework agreements reported among Direct Purchases link to the same kind of
record). From it Argos reads:
- the Buyer, from the institution fields of ContactDetails, keyed as notices key it;
- the Supplier, from the Vendor fields of Information;
- the Lots the Contract covers, each with its number of offers and its highest and lowest
  offer. The record of an undivided Tender lists no Lots: its one Lot's figures are in
  Information;
- the Bidders (Information.VendorOfferers), and the members of the Supplier's joint Offer
  and its subcontractors (Information.GroupBidMembers);
- the Contract's number, dates and value with and without VAT, and its duration as
  signed (OtherDetails, read by `pipeline.durations`);
- its Tender's Procedure Type: the portal's id for it (TypeOfProcedureId), and its name in
  words (TypeOfProcedure);
- the realized-Contract reports it links to (NoificationRealizedContractsLinks, sic; read
  by `pipeline.realized_contracts`). A record fetched before its report was published
  links to none.

Contact persons, phones, faxes, e-mail addresses and Beneficial Owners are never read
(ADR-0004). A number field that could hold a person's ЕМБГ is never stored or used as a
key (`pipeline.reading.registration_number`). Of a group member or subcontractor only the
name and a 7-digit ЕМБС are read, and one without such an ЕМБС is left out.

Rules, from 529 live records of December 2026 (the rules for Suppliers and Bidders are in
`pipeline.parties`, those for Offers in `pipeline.offers`):
- The Bidder list covers the Contract's Lots together, so it is exact per Lot only when
  the record says the Tender is undivided.
- An Offer is stored only where its price is known, with how it is known.
- A Contract is linked to the one Tender with its notice number, once Argos has it.
- A Buyer's name, address and category come from its notices: a Contract record only adds
  a Buyer that no notice gives.
- The Procedure Type is kept as notices give it, by the portal's code: notices give the
  code with the same id (TypeOfProcedureId 1 is Open, 13 LowEstimatedValueProcedure and 14
  SimplifiedOpenProcedure, in notices and in the annexes list's TypeOfProcedureStr). No
  notice seen had ids 7, 9 or 17: their words in the records are the legal names of the
  codes ProcedureForTalkingWithoutPreviousAnnouncement ("Постапка со преговарање без
  претходно објавување на оглас"), QualificationSystem ("Оглас за воспоставување на
  квалификациски систем") and SpecialServices ("Посебни услуги"). Of 529 records 521 had
  ids 1, 13 or 14. Another id is kept in the record's words.
"""

import itertools
import json
import logging
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, select

from db.schema import award, bidder, buyer, contract, offer, supplier, tender
from pipeline import durations
from pipeline.offers import (
    OTHER_OF_TWO,
    Lot,
    flag_unit_prices,
    offer_price,
    other_of_two,
    supplier_prices,
)
from pipeline.parties import (
    BIDDER,
    GROUP_MEMBER,
    SUBCONTRACTOR,
    Parties,
    Party,
    embs,
    party_key,
)
from pipeline.reading import (
    buyer_key,
    json_object,
    money,
    portal_date,
    portal_datetime,
    portal_id,
    registration_number,
    text,
    whole_number,
)
from pipeline.realized_contracts import linked_reports
from pipeline.writing import Row, insert_new, replace, upsert
from scraper import snapshot_log
from scraper.kinds import CONTRACT_DETAIL
from scraper.portal import BASE_URL, SOURCE
from scraper.snapshot_log import Snapshot

_log = logging.getLogger(__name__)

_BATCH = 200  # Records written together
# The portal's code for a Procedure Type, as notices give it, by its id (TypeOfProcedureId).
_PROCEDURE_TYPES = {
    1: "Open",
    7: "ProcedureForTalkingWithoutPreviousAnnouncement",
    9: "QualificationSystem",
    13: "LowEstimatedValueProcedure",
    14: "SimplifiedOpenProcedure",
    17: "SpecialServices",
}


@dataclass(frozen=True)
class _Contract:
    """What the core tables need from one Contract record."""

    buyer: Row
    contract: Row  # All but tender_id, which comes from the Tenders Argos has
    supplier: Party
    lots: list[Lot]
    parties: list[tuple[Party, str]]  # The Bidders, group members and subcontractors

    @property
    def id(self) -> UUID:
        contract_id: UUID = self.contract["id"]
        return contract_id

    @property
    def bidders_exact_per_lot(self) -> bool:
        exact: bool = self.contract["bidders_exact_per_lot"]
        return exact


def normalise_contracts(connection: Connection, parties: Parties) -> None:
    """Write the latest snapshot of every Contract record into the Contract, Award, Bidder
    and Offer tables, and let `parties` learn what each says about its parties.

    Their parties get a provisional Supplier row, which `Parties.write` brings up to date
    once every record that names parties has been seen.
    """
    tenders = _tenders_by_notice_number(connection)
    notice_buyers = set(connection.scalars(select(tender.c.buyer_id).distinct()))
    snapshots = snapshot_log.current(connection, SOURCE, CONTRACT_DETAIL.url)
    for batch in itertools.batched(snapshots, _BATCH):
        records = list(_readable(batch))
        for record in records:
            parties.see(
                record.supplier,
                record.parties,
                published_at=record.contract["published_at"],
                snapshot_id=record.contract["snapshot_id"],
            )
        _write(connection, records, tenders, notice_buyers, parties)


def contract_page(contract_id: UUID) -> str:
    """The Contract's page on the portal, as the portal's own pages link to it."""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie-acpp/{contract_id}"


def _readable(snapshots: tuple[Snapshot, ...]) -> Iterator[_Contract]:
    for snapshot in snapshots:
        record = _read_contract(snapshot)
        if record is None:
            _log.warning(
                "Snapshot %d holds no readable Contract; its Contract is unchanged.", snapshot.id
            )
            continue
        yield record


def _tenders_by_notice_number(connection: Connection) -> dict[str, UUID]:
    """The Tender of each notice number that exactly one Tender has."""
    tenders: dict[str, list[UUID]] = defaultdict(list)
    for notice_number, tender_id in connection.execute(select(tender.c.notice_number, tender.c.id)):
        tenders[notice_number].append(tender_id)
    return {number: ids[0] for number, ids in tenders.items() if len(ids) == 1}


def _write(
    connection: Connection,
    records: list[_Contract],
    tenders: dict[str, UUID],
    notice_buyers: set[str],
    parties: Parties,
) -> None:
    """Write a batch of records, their parties' provisional rows, and their Buyers where no
    notice gives them, the latest snapshot's spelling winning."""
    if not records:
        return
    ids = [record.id for record in records]
    upsert(
        connection,
        buyer,
        [record.buyer for record in records if record.buyer["id"] not in notice_buyers],
        ["id"],
    )
    keys = {record.supplier.key for record in records} | {
        party.key for record in records for party, _ in record.parties
    }
    insert_new(connection, supplier, [parties.row(key) for key in sorted(keys)], ["id"])
    upsert(
        connection,
        contract,
        [
            {**record.contract, "tender_id": tenders.get(record.contract["notice_number"])}
            for record in records
        ],
        ["id"],
    )
    replace(
        connection,
        award,
        [row for record in records for row in _awards(record)],
        ["contract_id", "lot_number"],
        within=award.c.contract_id.in_(ids),
    )
    replace(
        connection,
        bidder,
        [
            {"contract_id": record.id, "supplier_id": party.key, "role": role}
            for record in records
            for party, role in record.parties
        ],
        ["contract_id", "supplier_id", "role"],
        within=bidder.c.contract_id.in_(ids),
    )
    replace(
        connection,
        offer,
        [row for record in records for row in _offers(record)],
        ["contract_id", "lot_number", "supplier_id"],
        within=offer.c.contract_id.in_(ids),
    )


def _read_contract(snapshot: Snapshot) -> _Contract | None:
    """What the core tables need from a Contract record, or None if it has none."""
    try:
        record = json.loads(snapshot.content)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    contact = json_object(record.get("ContactDetails"))
    information = json_object(record.get("Information"))
    contract_id = portal_id(record.get("Id"))
    notice_number = text(record.get("DecisionNumber"))
    buyer_name = text(contact.get("ContractingInstitutionName"))
    subject = text(record.get("Subject"))
    supplier_party = _supplier(information)
    if not (contract_id and notice_number and buyer_name and subject and supplier_party):
        return None

    address = text(contact.get("ContractingInstitutionAddress"))
    city = text(contact.get("ContractingInstitutionCity"))
    buyer_id = buyer_key(buyer_name, address, city)
    value_without_vat = money(information.get("AssignedValueWithoutVat"))
    lots = flag_unit_prices(_lots(record.get("Lots"), information, subject), value_without_vat)
    group = json_object(information.get("GroupBidMembers"))
    parties = _unique(
        [(party, BIDDER) for party in _bidders(information.get("VendorOfferers"))]
        + [(party, GROUP_MEMBER) for party in _members(group.get("GroupEoMembers"))]
        + [(party, SUBCONTRACTOR) for party in _members(group.get("SubcontractorMembers"))]
    )

    return _Contract(
        buyer={
            "id": buyer_id,
            "name": buyer_name,
            "address": address,
            "city": city,
            "category": text(contact.get("ContractingInstitutionCategory")),
        },
        contract={
            "id": contract_id,
            "notice_number": notice_number,
            "buyer_id": buyer_id,
            "supplier_id": supplier_party.key,
            "subject": subject,
            "procedure_type": _procedure_type(record),
            "contract_number": text(information.get("ContractNumber")),
            "signed_on": portal_date(information.get("AssignementDate")),
            "published_at": portal_datetime(record.get("AnnouncementDate")),
            "value_with_vat": money(information.get("AssignedValue")),
            "value_without_vat": value_without_vat,
            "is_framework_agreement": bool(record.get("IsFrameworkAgreement")),
            **durations.duration(record.get("OtherDetails")).columns(),
            "realization_report_ids": linked_reports(
                record.get("NoificationRealizedContractsLinks")
            ),
            "bidders_exact_per_lot": record.get("IsDividable") is False,
            "portal_url": contract_page(contract_id),
            "snapshot_id": snapshot.id,
        },
        supplier=supplier_party,
        lots=lots,
        parties=parties,
    )


def _procedure_type(record: dict[str, Any]) -> str | None:
    """The Tender's Procedure Type, by the portal's code; in the record's words where Argos
    knows no code for its id."""
    procedure_type_id = whole_number(record.get("TypeOfProcedureId"))
    if procedure_type_id in _PROCEDURE_TYPES:
        return _PROCEDURE_TYPES[procedure_type_id]
    return text(record.get("TypeOfProcedure"))


def _supplier(information: dict[str, Any]) -> Party | None:
    name = text(information.get("VendorName"))
    if name is None:
        return None
    return Party(
        party_key(information.get("VendorEmb"), name),
        name,
        address=text(information.get("VendorAddress")),
        city=text(information.get("VendorCity")),
    )


def _bidders(vendor_offerers: object) -> Iterator[Party]:
    """The record's list of Bidders. Their phones, faxes and e-mail addresses stay unread."""
    for item in vendor_offerers if isinstance(vendor_offerers, list) else []:
        if isinstance(item, dict) and (name := text(item.get("Name"))):
            domestic = item.get("HomeVendor")
            yield Party(
                party_key(item.get("Embs"), name),
                name,
                edb=registration_number(item.get("TaxNumber")),
                address=text(item.get("Address")),
                city=text(item.get("Settlement")),
                domestic=domestic if isinstance(domestic, bool) else None,
            )


def _members(members: object) -> Iterator[Party]:
    """Group members or subcontractors with a 7-digit ЕМБС: their name, and nothing else."""
    for item in members if isinstance(members, list) else []:
        if not isinstance(item, dict):
            continue
        key, name = embs(item.get("Embg")), text(item.get("Name"))
        if key and name:
            yield Party(key, name)


def _unique(parties: list[tuple[Party, str]]) -> list[tuple[Party, str]]:
    """Each party once per role: the first time the record names it so."""
    unique: dict[tuple[str, str], tuple[Party, str]] = {}
    for party, role in parties:
        unique.setdefault((party.key, role), (party, role))
    return list(unique.values())


def _lots(record_lots: object, information: dict[str, Any], subject: str) -> list[Lot]:
    """The Lots the Contract covers; for an undivided Tender, its one Lot from Information."""
    lots: dict[int, Lot] = {}
    for item in record_lots if isinstance(record_lots, list) else []:
        if isinstance(item, dict) and (number := whole_number(item.get("Number"))) is not None:
            lots[number] = _lot(number, text(item.get("Subject")) or subject, item)
    return list(lots.values()) or [_lot(1, subject, information)]


def _lot(number: int, subject: str, figures: dict[str, Any]) -> Lot:
    return Lot(
        number,
        subject,
        whole_number(figures.get("NumberOfOffers")),
        offer_price(figures.get("HighestOfferValue")),
        offer_price(figures.get("LowestOfferValue")),
    )


def _awards(record: _Contract) -> list[Row]:
    return [
        {
            "contract_id": record.id,
            "lot_number": lot.number,
            "subject": lot.subject,
            "number_of_offers": lot.offers,
            "highest_offer": lot.highest,
            "lowest_offer": lot.lowest,
            "offers_are_unit_prices": lot.unit_prices,
        }
        for lot in record.lots
    ]


def _offers(record: _Contract) -> list[Row]:
    """The Offers whose price is known: the Supplier's, and on a 2-Offer Lot of an undivided
    Tender, the other Bidder's too."""
    known = supplier_prices(record.lots, record.contract["value_without_vat"])
    other_bidder = _other_bidder(record)
    rows: list[Row] = []
    for lot in record.lots:
        if lot.number not in known:
            continue
        price, source = known[lot.number]
        rows.append(_offer(record, lot, record.supplier.key, price, source))
        other_price = other_of_two(lot, price)
        if other_bidder and other_price is not None:
            rows.append(_offer(record, lot, other_bidder, other_price, OTHER_OF_TWO))
    return rows


def _offer(record: _Contract, lot: Lot, supplier_id: str, price: Decimal, source: str) -> Row:
    return {
        "contract_id": record.id,
        "lot_number": lot.number,
        "supplier_id": supplier_id,
        "price": price,
        "source": source,
    }


def _other_bidder(record: _Contract) -> str | None:
    """The one Bidder besides the Supplier, when the Bidder list is exact per Lot and names
    just those two."""
    bidders = [party.key for party, role in record.parties if role == BIDDER]
    others = [key for key in bidders if key != record.supplier.key]
    if not record.bidders_exact_per_lot or len(bidders) != 2 or len(others) != 1:
        return None
    return others[0]
