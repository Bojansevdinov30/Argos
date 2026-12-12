"""Direct Purchases and Contracts concluded under framework agreements, linked to their
Buyers and Suppliers, and each Contract's Procedure Type.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "contract",
        sa.Column(
            "procedure_type",
            sa.Text(),
            nullable=True,
            comment="Its Tender's Procedure Type: the portal's code, as notices give it (e.g. "
            "Open); in the record's words where Argos knows no code for it.",
        ),
    )

    op.create_table(
        "direct_purchase",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="The portal's id for the row that reports it.",
        ),
        sa.Column(
            "buyer_id",
            sa.Text(),
            nullable=False,
            comment="The Buyer that a Tender or Contract names by the row's name, where exactly "
            "one does; else a Buyer known by that name alone.",
        ),
        sa.Column(
            "supplier_id",
            sa.Text(),
            nullable=True,
            comment="The Supplier, by the ЕМБС the row gives; null where it gives none, as for "
            "a Supplier who may be a natural person.",
        ),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("contract_type", sa.Text(), nullable=True, comment="Goods, Services or Works."),
        sa.Column(
            "service_category",
            sa.Text(),
            nullable=True,
            comment="For special services, their category as the portal names it, e.g. Hotel "
            "and catering services.",
        ),
        sa.Column(
            "purchased_on", sa.Date(), nullable=True, comment="The day of the purchase's contract."
        ),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the Buyer reported it.",
        ),
        sa.Column(
            "value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars. The row gives no value without VAT.",
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot (a page of the Direct Purchases list) this row was read from.",
        ),
        sa.ForeignKeyConstraint(
            ["buyer_id"], ["buyer.id"], name=op.f("fk_direct_purchase_buyer_id_buyer")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_direct_purchase_snapshot_id_snapshot")
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_direct_purchase_supplier_id_supplier")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_direct_purchase")),
        comment="A purchase below the threshold at which the procurement law applies, which a "
        "Buyer reports quarterly. Not a Tender: it has no notice, Offers or Lots.",
    )
    op.create_index(
        op.f("ix_direct_purchase_buyer_id"), "direct_purchase", ["buyer_id"], unique=False
    )
    op.create_index(
        op.f("ix_direct_purchase_supplier_id"), "direct_purchase", ["supplier_id"], unique=False
    )
    op.execute("alter table direct_purchase enable row level security")

    op.create_table(
        "call_off",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="The portal's id for the row that reports it.",
        ),
        sa.Column(
            "buyer_id",
            sa.Text(),
            nullable=False,
            comment="The Buyer that a Tender or Contract names by the row's name, where exactly "
            "one does; else a Buyer known by that name alone. It need not be the framework "
            "agreement's Buyer.",
        ),
        sa.Column(
            "supplier_id",
            sa.Text(),
            nullable=True,
            comment="The Supplier, by the ЕМБС the row gives; null where it gives none.",
        ),
        sa.Column(
            "framework_agreement_id",
            sa.Uuid(),
            nullable=True,
            comment="The framework agreement's Contract, the record the portal links the row "
            "to; null until Argos has that record.",
        ),
        sa.Column(
            "notice_number",
            sa.Text(),
            nullable=True,
            comment="The framework agreement's notice, as the row names it.",
        ),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("contract_type", sa.Text(), nullable=True, comment="Goods, Services or Works."),
        sa.Column(
            "signed_on", sa.Date(), nullable=True, comment="The day the contract was concluded."
        ),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the Buyer reported it.",
        ),
        sa.Column(
            "value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars. The row gives no value without VAT.",
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot (a page of the Direct Purchases list) this row was read from.",
        ),
        sa.ForeignKeyConstraint(
            ["buyer_id"], ["buyer.id"], name=op.f("fk_call_off_buyer_id_buyer")
        ),
        sa.ForeignKeyConstraint(
            ["framework_agreement_id"],
            ["contract.id"],
            name=op.f("fk_call_off_framework_agreement_id_contract"),
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_call_off_snapshot_id_snapshot")
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_call_off_supplier_id_supplier")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_call_off")),
        comment="A Contract concluded under a framework agreement, as the Buyer reports it "
        "quarterly in the Direct Purchases list. Neither a Direct Purchase nor a Tender.",
    )
    op.create_index(op.f("ix_call_off_buyer_id"), "call_off", ["buyer_id"], unique=False)
    op.create_index(
        op.f("ix_call_off_framework_agreement_id"),
        "call_off",
        ["framework_agreement_id"],
        unique=False,
    )
    op.create_index(op.f("ix_call_off_supplier_id"), "call_off", ["supplier_id"], unique=False)
    op.execute("alter table call_off enable row level security")

    _comment_parties(
        buyer_id="Curated ID, built from the normalised name and address; from the name alone "
        "for a Buyer that only the Direct Purchases list names.",
        supplier="A Bidder or Supplier: every party a Contract record names, whether or not it "
        "won an Award, and every Supplier the Direct Purchases list names by its ЕМБС.",
        first_seen="When a Contract record, Direct Purchase or Contract concluded under a "
        "framework agreement naming it was first published.",
        supplier_alias="Every spelling of a Supplier's name that the Contract records and the "
        "Direct Purchases list use.",
    )


def downgrade() -> None:
    _comment_parties(
        buyer_id="Curated ID, built from the normalised name and address.",
        supplier="A Bidder or Supplier: every party a Contract record names, whether or not it "
        "won an Award.",
        first_seen="When a Contract record naming it was first published.",
        supplier_alias="Every spelling of a Supplier's name that the Contract records use.",
    )
    op.drop_table("call_off")
    op.drop_table("direct_purchase")
    op.drop_column("contract", "procedure_type")


def _comment_parties(*, buyer_id: str, supplier: str, first_seen: str, supplier_alias: str) -> None:
    """Describe Buyers and Suppliers as the schema of this revision has them."""
    op.alter_column("buyer", "id", existing_type=sa.Text(), comment=buyer_id)
    op.create_table_comment("supplier", supplier)
    op.alter_column("supplier", "first_seen", existing_type=sa.Date(), comment=first_seen)
    op.create_table_comment("supplier_alias", supplier_alias)
