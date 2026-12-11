"""The snapshot log, and Buyers, Tenders and Lots.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "snapshot",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(
            "source", sa.Text(), nullable=False, comment="The public source, such as e-nabavki."
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column(
            "request_body", sa.Text(), nullable=False, comment="The body sent; empty for a GET."
        ),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "content",
            sa.LargeBinary(),
            nullable=False,
            comment="The response body, byte for byte.",
        ),
        sa.Column("content_hash", sa.Text(), nullable=False, comment="SHA-256 of content, in hex."),
        sa.Column(
            "previous_hash",
            sa.Text(),
            nullable=False,
            comment="entry_hash of the entry before this one; 64 zeros for the first entry.",
        ),
        sa.Column(
            "entry_hash",
            sa.Text(),
            nullable=False,
            comment="SHA-256 over this entry's fields, content_hash and previous_hash.",
        ),
        sa.Column(
            "supersedes",
            sa.BigInteger(),
            nullable=True,
            comment="The entry this one supersedes: an earlier, different response to the "
            "same request.",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes"], ["snapshot.id"], name=op.f("fk_snapshot_supersedes_snapshot")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshot")),
        sa.UniqueConstraint("entry_hash", name=op.f("uq_snapshot_entry_hash")),
        sa.UniqueConstraint("previous_hash", name=op.f("uq_snapshot_previous_hash")),
        sa.UniqueConstraint("supersedes", name=op.f("uq_snapshot_supersedes")),
        comment="Every raw response from a public source, append-only and hash-chained (ADR-0002).",
    )
    op.create_index(op.f("ix_snapshot_url"), "snapshot", ["url"], unique=False)
    op.create_index(
        "ix_snapshot_request_body",
        "snapshot",
        ["request_body"],
        unique=False,
        postgresql_using="hash",
    )
    op.execute("alter table snapshot enable row level security")
    # Append-only (ADR-0002): the database itself refuses to change or remove an entry.
    op.execute(
        """
        create function snapshot_refuse_change() returns trigger
        language plpgsql set search_path = '' as $$
        begin
            raise exception 'The snapshot log is append-only (ADR-0002): % refused.', tg_op;
        end;
        $$
        """
    )
    op.execute(
        "create trigger snapshot_append_only before update or delete on snapshot"
        " for each row execute function snapshot_refuse_change()"
    )
    op.execute(
        "create trigger snapshot_never_truncated before truncate on snapshot"
        " for each statement execute function snapshot_refuse_change()"
    )

    op.create_table(
        "buyer",
        sa.Column(
            "id",
            sa.Text(),
            nullable=False,
            comment="Curated ID, built from the normalised name and address.",
        ),
        sa.Column("name", sa.Text(), nullable=False, comment="The latest spelling seen."),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column(
            "category",
            sa.Text(),
            nullable=True,
            comment="The kind of institution, as the portal words it.",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_buyer")),
        comment="A public institution that runs Tenders and signs their Contracts.",
    )
    op.execute("alter table buyer enable row level security")

    op.create_table(
        "tender",
        sa.Column("id", sa.Uuid(), nullable=False, comment="The portal's id for the notice."),
        sa.Column("notice_number", sa.Text(), nullable=False),
        sa.Column("buyer_id", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column(
            "procedure_type", sa.Text(), nullable=False, comment="The portal's code, e.g. Open."
        ),
        sa.Column("contract_type", sa.Text(), nullable=True, comment="Goods, Services or Works."),
        sa.Column(
            "cpv_codes", sa.ARRAY(sa.Text()), nullable=False, comment="Main CPV codes first."
        ),
        sa.Column(
            "estimated_value",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars without VAT; only when the Buyer published it.",
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bid_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_divided", sa.Boolean(), nullable=False, comment="Divided into Lots."),
        sa.Column("has_e_auction", sa.Boolean(), nullable=False),
        sa.Column("is_framework_agreement", sa.Boolean(), nullable=False),
        sa.Column(
            "portal_url", sa.Text(), nullable=False, comment="The notice's page on e-nabavki."
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot this row was read from.",
        ),
        sa.ForeignKeyConstraint(["buyer_id"], ["buyer.id"], name=op.f("fk_tender_buyer_id_buyer")),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_tender_snapshot_id_snapshot")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tender")),
        comment="One procurement run, published under a notice number.",
    )
    op.create_index(op.f("ix_tender_buyer_id"), "tender", ["buyer_id"], unique=False)
    op.create_index(op.f("ix_tender_notice_number"), "tender", ["notice_number"], unique=False)
    op.execute("alter table tender enable row level security")

    op.create_table(
        "lot",
        sa.Column("tender_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tender_id"],
            ["tender.id"],
            name=op.f("fk_lot_tender_id_tender"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tender_id", "number", name=op.f("pk_lot")),
        comment="A separately awarded part of a Tender. An undivided Tender has exactly one.",
    )
    op.execute("alter table lot enable row level security")


def downgrade() -> None:
    op.drop_table("lot")
    op.drop_table("tender")
    op.drop_table("buyer")
    op.drop_table("snapshot")
    op.execute("drop function snapshot_refuse_change()")
