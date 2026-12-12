"""Annexes, realized Contracts and cancellations, and the duration of each Contract.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "contract",
        sa.Column(
            "duration_months",
            sa.Integer(),
            nullable=True,
            comment="The duration as signed, in months; with duration_days, starts_on and "
            "ends_on, as much of it as the record gives.",
        ),
    )
    op.add_column(
        "contract",
        sa.Column(
            "duration_days", sa.Integer(), nullable=True, comment="The duration as signed, in days."
        ),
    )
    op.add_column(
        "contract",
        sa.Column(
            "starts_on",
            sa.Date(),
            nullable=True,
            comment="The first day of the duration as signed.",
        ),
    )
    op.add_column(
        "contract",
        sa.Column(
            "ends_on", sa.Date(), nullable=True, comment="The last day of the duration as signed."
        ),
    )
    op.add_column(
        "contract",
        sa.Column(
            "realization_report_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'"),
            nullable=False,
            comment="The portal's ids of the realized-Contract reports the record links to.",
        ),
    )
    op.create_index(
        "ix_contract_realization_report_ids",
        "contract",
        ["realization_report_ids"],
        unique=False,
        postgresql_using="gin",
    )

    op.create_table(
        "annex",
        sa.Column(
            "id", sa.Uuid(), nullable=False, comment="The portal's id for the Annex's record."
        ),
        sa.Column(
            "contract_id",
            sa.Uuid(),
            nullable=True,
            comment="The Contract it changes; null until Argos has that Contract.",
        ),
        sa.Column("notice_number", sa.Text(), nullable=False, comment="The Tender's notice."),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "old_value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars: the Contract's value before this Annex, which an earlier Annex "
            "may have set.",
        ),
        sa.Column(
            "new_value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars: the value this Annex sets.",
        ),
        sa.Column(
            "value_increase_percent",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
            comment="How much the new value is above the old one, in percent of the old one; "
            "negative for a cut.",
        ),
        sa.Column(
            "changes_duration", sa.Boolean(), nullable=False, comment="The record says it does."
        ),
        sa.Column(
            "duration_months",
            sa.Integer(),
            nullable=True,
            comment="The duration this Annex sets, in months; with duration_days, starts_on "
            "and ends_on, as the Buyer entered it. Some Buyers enter only the extension.",
        ),
        sa.Column(
            "duration_days",
            sa.Integer(),
            nullable=True,
            comment="The duration this Annex sets, in days.",
        ),
        sa.Column(
            "starts_on",
            sa.Date(),
            nullable=True,
            comment="The first day of the duration this Annex sets.",
        ),
        sa.Column(
            "ends_on",
            sa.Date(),
            nullable=True,
            comment="The last day of the duration this Annex sets.",
        ),
        sa.Column(
            "duration_change_months",
            sa.Integer(),
            nullable=True,
            comment="How many months longer the Contract runs than it did as signed, where the "
            "Annex and the Contract both give the duration in months but not both an end date. "
            "Null when the Annex gives no more months than the Contract had: it then most "
            "likely gives only the extension. Null too for an Annex that says it doesn't "
            "change the duration.",
        ),
        sa.Column(
            "duration_change_days",
            sa.Integer(),
            nullable=True,
            comment="How many days later the Contract ends than it did as signed, where both "
            "give an end date (negative when earlier). Else, where both give the duration in "
            "days but not both in months, how many days longer it runs, if it runs longer. "
            "Null for an Annex that says it doesn't change the duration.",
        ),
        sa.Column(
            "legal_ground_codes",
            postgresql.ARRAY(sa.Integer()),
            nullable=False,
            comment="The portal's codes for the legal grounds the Annex names.",
        ),
        sa.Column(
            "legal_grounds",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            comment="Those grounds in the law's words, in the same order.",
        ),
        sa.Column(
            "reason",
            sa.Text(),
            nullable=True,
            comment="The Buyer's reason for the Annex, in its words.",
        ),
        sa.Column(
            "portal_url", sa.Text(), nullable=False, comment="The Annex's page on e-nabavki."
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot this row was read from.",
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"], ["contract.id"], name=op.f("fk_annex_contract_id_contract")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_annex_snapshot_id_snapshot")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_annex")),
        comment="A change to a signed Contract's value, duration or terms.",
    )
    op.create_index(op.f("ix_annex_contract_id"), "annex", ["contract_id"], unique=False)
    op.create_index(op.f("ix_annex_notice_number"), "annex", ["notice_number"], unique=False)
    op.execute("alter table annex enable row level security")

    op.create_table(
        "realized_contract",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="The portal's id for the report: its page's, and the one Contract records "
            "link to.",
        ),
        sa.Column(
            "contract_id",
            sa.Uuid(),
            nullable=True,
            comment="The Contract it reports on; null until Argos has it (see linked_by).",
        ),
        sa.Column(
            "linked_by",
            sa.Text(),
            nullable=True,
            comment="How the Contract was found: contract_record, the one Contract whose record "
            "links to the report; or notice_lots_supplier, for a report no Contract record "
            "links to, the one Contract with its notice number, its Lots and its Supplier's "
            "name. Null while it has no Contract.",
        ),
        sa.Column("notice_number", sa.Text(), nullable=False, comment="The Tender's notice."),
        sa.Column(
            "supplier_name",
            sa.Text(),
            nullable=True,
            comment="The Supplier, as the record names it.",
        ),
        sa.Column(
            "lot_numbers",
            postgresql.ARRAY(sa.Integer()),
            nullable=False,
            comment="The Lots its Contract covers; empty for an undivided Tender.",
        ),
        sa.Column(
            "contract_value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars: the Contract's value as the record gives it, after any Annexes.",
        ),
        sa.Column(
            "realized_value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars, as the Buyer reported.",
        ),
        sa.Column(
            "paid_value_with_vat",
            sa.Numeric(precision=18, scale=2),
            nullable=True,
            comment="Denars, as the Buyer reported. Some report 0 paid of an amount realized.",
        ),
        sa.Column(
            "extent",
            sa.Text(),
            nullable=True,
            comment="How far it was realized: full, partial or not_realized, as the Buyer "
            "reported; null for any other answer.",
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "portal_url", sa.Text(), nullable=False, comment="The report's page on e-nabavki."
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot this row was read from.",
        ),
        sa.CheckConstraint(
            "extent in ('full', 'partial', 'not_realized')",
            name=op.f("ck_realized_contract_extent"),
        ),
        sa.CheckConstraint(
            "linked_by in ('contract_record', 'notice_lots_supplier')",
            name=op.f("ck_realized_contract_linked_by"),
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"], ["contract.id"], name=op.f("fk_realized_contract_contract_id_contract")
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["snapshot.id"],
            name=op.f("fk_realized_contract_snapshot_id_snapshot"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_realized_contract")),
        comment="A Buyer's report of how far a Contract was realized and paid.",
    )
    op.create_index(
        op.f("ix_realized_contract_contract_id"), "realized_contract", ["contract_id"], unique=False
    )
    op.create_index(
        op.f("ix_realized_contract_notice_number"),
        "realized_contract",
        ["notice_number"],
        unique=False,
    )
    op.execute("alter table realized_contract enable row level security")

    op.create_table(
        "cancellation",
        sa.Column("id", sa.Uuid(), nullable=False, comment="The portal's id for the cancellation."),
        sa.Column(
            "tender_id",
            sa.Uuid(),
            nullable=True,
            comment="The Tender it cancels, wholly or in some Lots; null until Argos has it.",
        ),
        sa.Column("notice_number", sa.Text(), nullable=False, comment="The Tender's notice."),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reason_code",
            sa.Integer(),
            nullable=True,
            comment="The portal's code for the reason. Code 10, cancelled by the State Appeals "
            "Commission, is an appeal outcome: part of the appeals validation label "
            "(ADR-0003), it must never feed a Risk Indicator.",
        ),
        sa.Column("reason", sa.Text(), nullable=True, comment="The reason, in the portal's words."),
        sa.Column(
            "explanation",
            sa.Text(),
            nullable=True,
            comment="The Buyer's explanation, where it gave one.",
        ),
        sa.Column(
            "cancels_some_lots",
            sa.Boolean(),
            nullable=False,
            comment="Only some of the Tender's Lots are cancelled. The portal doesn't say which.",
        ),
        sa.Column(
            "portal_url",
            sa.Text(),
            nullable=False,
            comment="The cancellation's page on e-nabavki.",
        ),
        sa.Column(
            "snapshot_id",
            sa.BigInteger(),
            nullable=False,
            comment="The snapshot (a page of the cancellations list) this row was read from.",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["snapshot.id"], name=op.f("fk_cancellation_snapshot_id_snapshot")
        ),
        sa.ForeignKeyConstraint(
            ["tender_id"], ["tender.id"], name=op.f("fk_cancellation_tender_id_tender")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cancellation")),
        comment="The cancellation of a Tender, or of some of its Lots.",
    )
    op.create_index(
        op.f("ix_cancellation_notice_number"), "cancellation", ["notice_number"], unique=False
    )
    op.create_index(op.f("ix_cancellation_tender_id"), "cancellation", ["tender_id"], unique=False)
    op.execute("alter table cancellation enable row level security")


def downgrade() -> None:
    op.drop_table("cancellation")
    op.drop_table("realized_contract")
    op.drop_table("annex")
    op.drop_index(
        "ix_contract_realization_report_ids", table_name="contract", postgresql_using="gin"
    )
    op.drop_column("contract", "realization_report_ids")
    op.drop_column("contract", "ends_on")
    op.drop_column("contract", "starts_on")
    op.drop_column("contract", "duration_days")
    op.drop_column("contract", "duration_months")
