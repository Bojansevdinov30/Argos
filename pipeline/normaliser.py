"""The normaliser: snapshots become the core tables.

It reads the latest snapshot of every record it knows how to read, and writes what the
records say: notices (pipeline/notices.py) become Buyers, Tenders and Lots, and Contract
records (pipeline/contracts.py) become Suppliers, Contracts, Awards, Bidders and Offers.
Notices go first: a Buyer's details come from its notices, and a Contract record only adds
a Buyer that no notice gives. Running it again on the same snapshots leaves the core
tables as they were.

The core tables follow the latest snapshots alone: a Buyer that no Tender or Contract
names any more is removed, and so is a Supplier that no Contract, Bidder or Offer names.
"""

from sqlalchemy import Connection, delete, exists

from db.schema import buyer, contract, tender
from pipeline.contracts import normalise_contracts
from pipeline.notices import normalise_notices


def normalise(connection: Connection) -> None:
    """Write the latest snapshots of notices and Contracts into the core tables."""
    normalise_notices(connection)
    normalise_contracts(connection)
    connection.execute(
        delete(buyer).where(
            ~exists().where(tender.c.buyer_id == buyer.c.id),
            ~exists().where(contract.c.buyer_id == buyer.c.id),
        )
    )
