"""The procurement rows the GNN's graph is built from, read once per run.

Plain Python rows, so the graph can be rebuilt cheaply for each cross-fitting fold without
going back to the database.
"""

from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

from sqlalchemy import Engine, text


class Buyer(NamedTuple):
    id: str
    city: str | None
    category: str | None


class Supplier(NamedTuple):
    id: str
    city: str | None
    address: str | None
    is_sole_trader: bool
    is_foreign: bool


class Contract(NamedTuple):
    id: str
    notice_number: str
    buyer_id: str
    supplier_id: str
    value: float | None
    day: date | None
    is_open: bool
    lots_with_offer_counts: int
    single_offer_lots: int
    market: str | None


class Party(NamedTuple):
    """A Supplier's part in a Contract's Tender, other than winning it."""

    contract_id: str
    supplier_id: str
    role: str  # bidder, group_member or subcontractor


class Offer(NamedTuple):
    contract_id: str
    lot_number: int
    supplier_id: str
    price: float


class DirectPurchase(NamedTuple):
    buyer_id: str
    supplier_id: str
    value: float | None
    day: date | None


class TenderMarket(NamedTuple):
    notice_number: str
    buyer_id: str
    market: str | None
    contract_type: str | None


@dataclass(frozen=True)
class Procurement:
    buyers: tuple[Buyer, ...]
    suppliers: tuple[Supplier, ...]
    contracts: tuple[Contract, ...]
    parties: tuple[Party, ...]
    offers: tuple[Offer, ...]
    direct_purchases: tuple[DirectPurchase, ...]
    tenders: tuple[TenderMarket, ...]
    as_of: date | None


# A Contract's day: of publication in Skopje, or else of signing. Its market: the CPV
# division (2 digits) of its Tender's main CPV code, where Argos has linked the Tender.
# Tenders are stored from those published in October 2026, so about 30% of Contracts
# have one; the rest have no market.
_CONTRACTS = """
select c.id::text, c.notice_number, c.buyer_id, c.supplier_id,
    coalesce(c.value_with_vat, c.value_without_vat * 1.18)::float8 as value,
    coalesce((c.published_at at time zone 'Europe/Skopje')::date, c.signed_on) as day,
    coalesce(c.procedure_type = 'Open', false) as is_open,
    coalesce(a.known, 0)::int, coalesce(a.single, 0)::int,
    left(t.cpv_codes[1], 2) as market
from contract c
left join lateral (
    select count(*) filter (where number_of_offers is not null) as known,
        count(*) filter (where number_of_offers = 1) as single
    from award where contract_id = c.id
) a on true
left join tender t on t.id = c.tender_id
order by c.id
"""

_QUERIES = {
    "buyers": "select id, city, category from buyer order by id",
    "suppliers": "select id, city, address, is_sole_trader, is_foreign from supplier order by id",
    "contracts": _CONTRACTS,
    "parties": "select contract_id::text, supplier_id, role from bidder "
    "order by contract_id, supplier_id, role",
    "offers": "select contract_id::text, lot_number, supplier_id, price::float8 from offer "
    "order by contract_id, lot_number, supplier_id",
    "direct_purchases": "select buyer_id, supplier_id, value_with_vat::float8, purchased_on "
    "from direct_purchase where supplier_id is not null order by id",
    "tenders": "select notice_number, buyer_id, left(cpv_codes[1], 2), contract_type from tender "
    "order by id",
}

_ROWS: dict[str, type[NamedTuple]] = {
    "buyers": Buyer,
    "suppliers": Supplier,
    "contracts": Contract,
    "parties": Party,
    "offers": Offer,
    "direct_purchases": DirectPurchase,
    "tenders": TenderMarket,
}


def load(engine: Engine) -> Procurement:
    """Every row the graph needs, from one snapshot: a backfill may be writing meanwhile."""
    rows: dict[str, tuple[NamedTuple, ...]] = {}
    with (
        engine.connect().execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        ) as connection,
        connection.begin(),
    ):
        for name, query in _QUERIES.items():
            row_type = _ROWS[name]
            rows[name] = tuple(row_type(*row) for row in connection.execute(text(query)))
    contracts = rows["contracts"]
    buyers = {b.id for b in rows["buyers"] if isinstance(b, Buyer)}
    suppliers = {s.id for s in rows["suppliers"] if isinstance(s, Supplier)}
    for c in contracts:
        assert isinstance(c, Contract)
        if c.buyer_id not in buyers or c.supplier_id not in suppliers:
            raise ValueError(f"Contract {c.id} names a Buyer or Supplier that wasn't read")
    days = [c.day for c in contracts if isinstance(c, Contract) and c.day is not None]
    return Procurement(
        buyers=rows["buyers"],  # type: ignore[arg-type]
        suppliers=rows["suppliers"],  # type: ignore[arg-type]
        contracts=contracts,  # type: ignore[arg-type]
        parties=rows["parties"],  # type: ignore[arg-type]
        offers=rows["offers"],  # type: ignore[arg-type]
        direct_purchases=rows["direct_purchases"],  # type: ignore[arg-type]
        tenders=rows["tenders"],  # type: ignore[arg-type]
        as_of=max(days) if days else None,
    )
