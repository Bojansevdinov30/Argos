"""Parties: the Suppliers and Bidders that Contract records and the Direct Purchases list
name, one row each.

- Suppliers and Bidders are keyed by ЕМБС, and every spelling of a name is kept as an
  alias. The name is the spelling in the latest-published record; within one record the
  Bidder list's spelling, which comes from the party's registration, wins over the
  Supplier's.
- A party without a 7-digit ЕМБС, such as a foreign Bidder ("FN61689 w"), is kept, keyed
  by the number it has; with no number, by its name. A number that could be a person's
  ЕМБГ is never used as a key or stored (ADR-0004): the party is then keyed by its name.
- A party is foreign when the Bidder list says it is not domestic. Where no Bidder list
  says, it is foreign when its record gives a registration number that is not a 7-digit
  ЕМБС. Not knowing is not foreign.
- Sole Traders are known by name: "трговец поединец", or "ТП" as a word.
- A party is first seen on the day the first record naming it was published: a Contract
  record, a Direct Purchase or a Contract concluded under a framework agreement.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from sqlalchemy import Connection, bindparam, delete, select

from db.schema import supplier, supplier_alias
from pipeline.reading import PORTAL_TIME_ZONE, comparable_name, digest, registration_number
from pipeline.writing import Row, upsert

BIDDER = "bidder"
GROUP_MEMBER = "group_member"
SUBCONTRACTOR = "subcontractor"

# An ЕМБС: 7 digits. Also the pattern of the SQL that tells a Supplier keyed by one.
EMBS_PATTERN = "[0-9]{7}"
_EMBS = re.compile(EMBS_PATTERN)
_OTHER_NUMBER = "x-"  # The key's prefix for a registration number that is not an ЕМБС
_NAME_ONLY = "n-"  # The key's prefix for a party the record gives no usable number for
_SOLE_TRADER = re.compile(r"\bтрговец поединец\b|\bтп\b")
_NEVER = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Party:
    """What one record says about a Supplier or Bidder."""

    key: str
    name: str
    edb: str | None = None
    address: str | None = None
    city: str | None = None
    domestic: bool | None = None  # The Bidder list's HomeVendor; None where it isn't given


def party_key(number: object, name: str) -> str:
    """The ЕМБС; else "x-" and the registration number the record gives; else "n-" and a
    digest of the name. A number that could be a person's ЕМБГ counts as none."""
    if number_as_embs := embs(number):
        return number_as_embs
    if registration := registration_number(number):
        return _OTHER_NUMBER + "".join(registration.split()).upper()
    return _NAME_ONLY + digest(comparable_name(name))


def embs(value: object) -> str | None:
    """The value, if it is a 7-digit ЕМБС."""
    number = registration_number(value)
    return number if number is not None and _EMBS.fullmatch(number) else None


def is_sole_trader(name: str) -> bool:
    """Whether the name is a Sole Trader's: "трговец поединец", or "ТП" as a word."""
    return _SOLE_TRADER.search(comparable_name(name)) is not None


_Order = tuple[datetime, int, int]  # A record's publication, its snapshot, a rank in it


@dataclass
class _Known:
    """What the records say about one party: each fact as the latest record gives it."""

    names: set[str] = field(default_factory=set)
    facts: dict[str, tuple[_Order, Any]] = field(default_factory=dict)
    first_seen: date | None = None

    def learn(self, order: _Order, **facts: object) -> None:
        for name, value in facts.items():
            if value is not None and (name not in self.facts or self.facts[name][0] <= order):
                self.facts[name] = (order, value)

    def fact(self, name: str) -> Any:
        return self.facts[name][1] if name in self.facts else None


class Parties:
    """Every Supplier and Bidder the records seen name, and what they say about each."""

    # Within one record: the Bidder list's spelling wins over the Supplier's.
    _RANKS: ClassVar[dict[str | None, int]] = {
        None: 0,  # The Supplier
        SUBCONTRACTOR: 1,
        GROUP_MEMBER: 1,
        BIDDER: 2,
    }

    def __init__(self) -> None:
        self._known: dict[str, _Known] = {}

    def see(
        self,
        supplier_party: Party,
        parties: list[tuple[Party, str]],
        *,
        published_at: datetime | None,
        snapshot_id: int,
    ) -> None:
        """Learn what one record says about its Supplier and the parties it names in a role."""
        named: list[tuple[Party, str | None]] = [(supplier_party, None), *parties]
        for party, role in named:
            known = self._known.setdefault(party.key, _Known())
            known.names.add(party.name)
            known.learn(
                (published_at or _NEVER, snapshot_id, self._RANKS[role]),
                name=party.name,
                edb=party.edb,
                address=party.address,
                city=party.city,
                domestic=party.domestic,
            )
            if published_at is not None:
                day = published_at.astimezone(PORTAL_TIME_ZONE).date()
                known.first_seen = min(known.first_seen or day, day)

    def row(self, key: str) -> Row:
        """The party's row in the Supplier table, from the records seen so far."""
        known = self._known[key]
        domestic = known.fact("domestic")
        return {
            "id": key,
            "name": known.fact("name"),
            "edb": known.fact("edb"),
            "address": known.fact("address"),
            "city": known.fact("city"),
            "is_sole_trader": any(is_sole_trader(name) for name in known.names),
            "is_foreign": not domestic if domestic is not None else key.startswith(_OTHER_NUMBER),
            "first_seen": known.first_seen,
        }

    def write(self, connection: Connection) -> None:
        """Bring every party's Supplier row and aliases up to date with all records seen."""
        upsert(connection, supplier, [self.row(key) for key in sorted(self._known)], ["id"])
        wanted = {(key, name) for key, known in self._known.items() for name in known.names}
        existing = {
            (row.supplier_id, row.name)
            for row in connection.execute(
                select(supplier_alias.c.supplier_id, supplier_alias.c.name)
            )
        }
        # Only the aliases of parties seen: a party named only by a record that is no
        # longer readable keeps its aliases, as its Contract keeps its rows.
        stale = [
            {"stale_supplier": key, "stale_name": name}
            for key, name in existing - wanted
            if key in self._known
        ]
        if stale:
            connection.execute(
                delete(supplier_alias).where(
                    supplier_alias.c.supplier_id == bindparam("stale_supplier"),
                    supplier_alias.c.name == bindparam("stale_name"),
                ),
                stale,
            )
        upsert(
            connection,
            supplier_alias,
            [{"supplier_id": key, "name": name} for key, name in sorted(wanted - existing)],
            ["supplier_id", "name"],
        )
