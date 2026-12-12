"""The normaliser: snapshots become the core tables.

It reads the latest snapshot of every record it knows how to read, and writes what the
records say:
- notices (pipeline/notices.py) become Buyers, Tenders and Lots;
- Contract records (pipeline/contracts.py) become Suppliers, Contracts, Awards, Bidders
  and Offers;
- the rows of the Direct Purchases list (pipeline/direct_purchases.py) become Direct
  Purchases and Contracts concluded under framework agreements, of those Buyers, from
  Suppliers keyed as Contract records key them;
- Annex records (pipeline/annexes.py) become Annexes of those Contracts;
- realized-Contract records (pipeline/realized_contracts.py) become reports of how far
  those Contracts were realized and paid;
- the rows of the cancellations list (pipeline/cancellations.py) become cancellations
  of those Tenders.

Each kind goes after the kinds it belongs to, so that it can be linked to them; a record
that comes before the record it belongs to is kept, unlinked, and a later run links it.
A Buyer's details come from its notices: a Contract record only adds a Buyer that no
notice gives, and the Direct Purchases list only one that no Tender or Contract names. A
Supplier's details come from every Contract record and row of the Direct Purchases list
that names it, the latest-published first. Running it again on the same snapshots leaves
the core tables as they were.

The core tables follow the latest snapshots alone: a Buyer that no Tender, Contract,
Direct Purchase or Contract concluded under a framework agreement names any more is
removed, and so is a Supplier that none of those, nor a Bidder or Offer, names. Annexes,
realized-Contract reports and cancellations name no Buyer or Supplier of their own, so they
keep none from being removed.
"""

from sqlalchemy import Connection, delete, exists

from db.schema import (
    bidder,
    buyer,
    call_off,
    contract,
    direct_purchase,
    offer,
    supplier,
    tender,
)
from pipeline.annexes import normalise_annexes
from pipeline.cancellations import normalise_cancellations
from pipeline.contracts import normalise_contracts
from pipeline.direct_purchases import normalise_direct_purchases
from pipeline.notices import normalise_notices
from pipeline.parties import Parties
from pipeline.realized_contracts import normalise_realized_contracts


def normalise(connection: Connection) -> None:
    """Write the latest snapshots of every kind the normaliser reads into the core tables."""
    normalise_notices(connection)
    parties = Parties()
    normalise_contracts(connection, parties)
    normalise_direct_purchases(connection, parties)
    parties.write(connection)
    _remove_unnamed_suppliers(connection)
    normalise_annexes(connection)
    normalise_realized_contracts(connection)
    normalise_cancellations(connection)
    _remove_unnamed_buyers(connection)


def _remove_unnamed_suppliers(connection: Connection) -> None:
    connection.execute(
        delete(supplier).where(
            ~exists().where(contract.c.supplier_id == supplier.c.id),
            ~exists().where(bidder.c.supplier_id == supplier.c.id),
            ~exists().where(offer.c.supplier_id == supplier.c.id),
            ~exists().where(direct_purchase.c.supplier_id == supplier.c.id),
            ~exists().where(call_off.c.supplier_id == supplier.c.id),
        )
    )


def _remove_unnamed_buyers(connection: Connection) -> None:
    connection.execute(
        delete(buyer).where(
            ~exists().where(tender.c.buyer_id == buyer.c.id),
            ~exists().where(contract.c.buyer_id == buyer.c.id),
            ~exists().where(direct_purchase.c.buyer_id == buyer.c.id),
            ~exists().where(call_off.c.buyer_id == buyer.c.id),
        )
    )
