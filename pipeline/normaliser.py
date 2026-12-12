"""The normaliser: snapshots become the core tables.

It reads the latest snapshot of every record it knows how to read, and writes what the
records say:
- notices (pipeline/notices.py) become Buyers, Tenders and Lots;
- Contract records (pipeline/contracts.py) become Suppliers, Contracts, Awards, Bidders
  and Offers;
- Annex records (pipeline/annexes.py) become Annexes of those Contracts;
- realized-Contract records (pipeline/realized_contracts.py) become reports of how far
  those Contracts were realized and paid;
- the rows of the cancellations list (pipeline/cancellations.py) become cancellations
  of those Tenders.

Each kind goes after the kinds it belongs to, so that it can be linked to them; a record
that comes before the record it belongs to is kept, unlinked, and a later run links it.
A Buyer's details come from its notices, and a Contract record only adds a Buyer that no
notice gives. Running it again on the same snapshots leaves the core tables as they were.

The core tables follow the latest snapshots alone: a Buyer that no Tender or Contract
names any more is removed, and so is a Supplier that no Contract, Bidder or Offer names.
Annexes, realized-Contract reports and cancellations name no Buyer or Supplier of their
own, so they keep none from being removed.
"""

from sqlalchemy import Connection, delete, exists

from db.schema import buyer, contract, tender
from pipeline.annexes import normalise_annexes
from pipeline.cancellations import normalise_cancellations
from pipeline.contracts import normalise_contracts
from pipeline.notices import normalise_notices
from pipeline.realized_contracts import normalise_realized_contracts


def normalise(connection: Connection) -> None:
    """Write the latest snapshots of every kind the normaliser reads into the core tables."""
    normalise_notices(connection)
    normalise_contracts(connection)
    normalise_annexes(connection)
    normalise_realized_contracts(connection)
    normalise_cancellations(connection)
    connection.execute(
        delete(buyer).where(
            ~exists().where(tender.c.buyer_id == buyer.c.id),
            ~exists().where(contract.c.buyer_id == buyer.c.id),
        )
    )
