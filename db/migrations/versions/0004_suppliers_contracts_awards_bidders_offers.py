"""Suppliers, Contracts, Awards, Bidders and Offers.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "supplier",
        sa.Column(
            "id",
            sa.Text(),
            nullable=False,
            comment="The ЕМБС (7 digits). A party without one: 'x-' and the registration number "
            "its record gives, or else 'n-' and a digest of its name. A number that could be a "
            "person's ЕМБГ is never used.",
        ),
        sa.Column("name", sa.Text(), nullable=False, comment="The latest spelling seen."),
        sa.Column(
            "edb",
            sa.Text(),
            nullable=True,
            comment="ЕДБ, the tax number, as the portal gives it; null where it could be a "
            "person's ЕМБГ.",
        ),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column(
            "is_sole_trader",
            sa.Boolean(),
            nullable=False,
            comment="Трговец поединец, by its name.",
        ),
        sa.Column(
            "is_foreign",
            sa.Boolean(),
            nullable=False,
            comment="The Bidder list says it is not domestic; where no list says, it has a "
            "registration number that is not an ЕМБС. Not knowing is not foreign.",
        ),
        sa.Column(
            "first_seen",
            sa.Date(),
            nullable=True,
            comment="When a Contract record naming it was first published.",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier")),
        comment="A Bidder or Supplier: every party a Contract record names, whether or not it "
        "won an Award.",
    )
    op.execute("alter table supplier enable row level security")

    op.create_table(
        "supplier_alias",
        sa.Column("supplier_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_supplier_alias_supplier_id_supplier"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("supplier_id", "name", name=op.f("pk_supplier_alias")),
        comment="Every spelling of a Supplier's name that the Contract records use.",
    )
    op.execute("alter table supplier_alias enable row level security")

    op.create_table(
        "contract",
        sa.Column(
            "id", sa.Uuid(), nullable=False, comment="The portal's id for the Contract's record."
        ),
        sa.Column("notice_number", sa.Text(), nullable=False, comment="The Tender's notice."),
        sa.Column(
            "tender_id",
            sa.Uuid(),
            nullable=True,
            comment="The one Tender with that notice number; null until Argos has it.",
        ),
        sa.Column("buyer_id", sa.Text(), nullable=False),
        sa.Column("supplier_id", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column(
            "contract_number", sa.Text(), nullable=True, comment="The Buyer's own number for it."
        ),
        sa.Column("signed_on", sa.Date(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "value_with_vat", sa.Numeric(precision=18, scale=2), nullable=True, comment="Denars."
        ),
        sa.Column(
            "value_without_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars. For a framework agreement, its ceiling.",
        ),
        sa.Column("is_framework_agreement", sa.Boolean(), nullable=False),
        sa.Column(
            "bidders_exact_per_lot",
            sa.Boolean(),
            nullable=False,
            comment="True when the record says the Tender is undivided, so its Bidders bid for "
            "its one Lot. "
            "Otherwise the portal lists Bidders without saying which Lots they bid for.",
        ),
        sa.Column(
            "portal_url", sa.Text(), nullable=False, comment="The Contract's page on e-nabavki."
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot this row was read from.",
        ),
        sa.ForeignKeyConstraint(
            ["buyer_id"], ["buyer.id"], name=op.f("fk_contract_buyer_id_buyer")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_contract_snapshot_id_snapshot")
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_contract_supplier_id_supplier")
        ),
        sa.ForeignKeyConstraint(
            ["tender_id"], ["tender.id"], name=op.f("fk_contract_tender_id_tender")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract")),
        comment="The agreement a Buyer and a Supplier signed after one or more Awards.",
    )
    op.create_index(op.f("ix_contract_buyer_id"), "contract", ["buyer_id"], unique=False)
    op.create_index(op.f("ix_contract_notice_number"), "contract", ["notice_number"], unique=False)
    op.create_index(op.f("ix_contract_supplier_id"), "contract", ["supplier_id"], unique=False)
    op.create_index(op.f("ix_contract_tender_id"), "contract", ["tender_id"], unique=False)
    op.execute("alter table contract enable row level security")

    op.create_table(
        "award",
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("lot_number", sa.Integer(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False, comment="The Lot's subject."),
        sa.Column("number_of_offers", sa.Integer(), nullable=True),
        sa.Column(
            "highest_offer",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars without VAT; null when unknown.",
        ),
        sa.Column(
            "lowest_offer",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars without VAT; null when unknown.",
        ),
        sa.Column(
            "offers_are_unit_prices",
            sa.Boolean(),
            nullable=False,
            comment="The highest and lowest offer look like prices per unit, not for the Lot: "
            "the highest is under 1% of the Lot's share of the Contract's value without VAT.",
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["contract.id"],
            name=op.f("fk_award_contract_id_contract"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("contract_id", "lot_number", name=op.f("pk_award")),
        comment="The Award of one Lot to a Contract's Supplier, with the Lot's Offers in figures.",
    )
    op.execute("alter table award enable row level security")

    op.create_table(
        "bidder",
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Text(), nullable=False),
        sa.Column(
            "role",
            sa.Text(),
            nullable=False,
            comment="bidder: in the record's list of Bidders. group_member: in the Supplier's "
            "joint Offer. subcontractor: named by the Supplier.",
        ),
        sa.CheckConstraint(
            "role in ('bidder', 'group_member', 'subcontractor')", name=op.f("ck_bidder_role")
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["contract.id"],
            name=op.f("fk_bidder_contract_id_contract"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_bidder_supplier_id_supplier")
        ),
        sa.PrimaryKeyConstraint("contract_id", "supplier_id", "role", name=op.f("pk_bidder")),
        comment="A party in a Contract's Tender: a Bidder, a member of the Supplier's joint "
        "Offer, or a subcontractor.",
    )
    op.create_index(op.f("ix_bidder_supplier_id"), "bidder", ["supplier_id"], unique=False)
    op.execute("alter table bidder enable row level security")

    op.create_table(
        "offer",
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("lot_number", sa.Integer(), nullable=False),
        sa.Column("supplier_id", sa.Text(), nullable=False),
        sa.Column(
            "price",
            sa.Numeric(precision=18, scale=2),
            nullable=False,
            comment="Denars without VAT.",
        ),
        sa.Column(
            "source",
            sa.Text(),
            nullable=False,
            comment="How the price is known. only_offer: the Lot's one Offer. equal_offers: the "
            "Lot's highest and lowest offer are equal. contract_value: the Contract's value "
            "without VAT matches it, alone or as the one sum of a highest or lowest offer per "
            "Lot. other_of_two: the other Offer of a two-Offer Lot whose Supplier's is known.",
        ),
        sa.CheckConstraint(
            "source in ('only_offer', 'equal_offers', 'contract_value', 'other_of_two')",
            name=op.f("ck_offer_source"),
        ),
        sa.ForeignKeyConstraint(
            ["contract_id", "lot_number"],
            ["award.contract_id", "award.lot_number"],
            name=op.f("fk_offer_contract_id_award"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_offer_supplier_id_supplier")
        ),
        sa.PrimaryKeyConstraint("contract_id", "lot_number", "supplier_id", name=op.f("pk_offer")),
        comment="One Bidder's Offer for a Lot, only where its price is known.",
    )
    op.create_index(op.f("ix_offer_supplier_id"), "offer", ["supplier_id"], unique=False)
    op.execute("alter table offer enable row level security")


def downgrade() -> None:
    op.drop_table("offer")
    op.drop_table("bidder")
    op.drop_table("award")
    op.drop_table("contract")
    op.drop_table("supplier_alias")
    op.drop_table("supplier")
