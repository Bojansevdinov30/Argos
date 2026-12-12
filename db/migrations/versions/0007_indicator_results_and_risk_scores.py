"""Risk Indicator results and Risk Scores, of the latest pipeline run.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "indicator_result",
        sa.Column(
            "indicator_id",
            sa.Text(),
            nullable=False,
            comment="The Risk Indicator, e.g. single_offer.",
        ),
        sa.Column(
            "subject_key",
            sa.Text(),
            nullable=False,
            comment="The subject the result is about, keyed as its level keys it: "
            "{notice_number}:{lot_number} for a Lot, the Contract's id for a Contract, "
            "{buyer_id}:{supplier_id} for a Buyer–Supplier pair.",
        ),
        sa.Column(
            "family", sa.Text(), nullable=False, comment="The Risk Indicator's Scheme Family."
        ),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column(
            "value",
            sa.Numeric(),
            nullable=True,
            comment="The indicator's own figure; null when it can't be computed.",
        ),
        sa.Column(
            "is_absolute", sa.Boolean(), nullable=False, comment="Absolute, not peer-relative."
        ),
        sa.Column(
            "has_data",
            sa.Boolean(),
            nullable=False,
            comment="The coverage flag: true for data, false for no data.",
        ),
        sa.Column(
            "no_data_reason",
            sa.Text(),
            nullable=True,
            comment="Why there is no data: a code of the indicator's.",
        ),
        sa.Column(
            "tender_id",
            sa.Uuid(),
            nullable=True,
            comment="The Tender the result counts for, if any. No foreign key: the normaliser "
            "may remove a Tender before the run replaces the results that name it.",
        ),
        sa.Column(
            "buyer_id",
            sa.Text(),
            nullable=True,
            comment="The Buyer the result counts for, if any.",
        ),
        sa.Column(
            "supplier_id",
            sa.Text(),
            nullable=True,
            comment="The Supplier the result counts for, if any: only one that may receive a "
            "Risk Score.",
        ),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The indicator's own evidence fields. Each source in it holds the page's "
            "portal_url and its snapshot_id; the snapshot gives the fetch time and hash, and "
            "the code catalogue the sentence.",
        ),
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("catalogue_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "level in ('lot', 'contract', 'buyer_supplier_pair')",
            name=op.f("ck_indicator_result_level"),
        ),
        sa.CheckConstraint(
            "state in ('triggered', 'not_triggered', 'no_data')",
            name=op.f("ck_indicator_result_state"),
        ),
        sa.CheckConstraint(
            "has_data = (state <> 'no_data')", name=op.f("ck_indicator_result_has_data")
        ),
        sa.CheckConstraint(
            "(no_data_reason is null) = has_data",
            name=op.f("ck_indicator_result_no_data_reason"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["pipeline_run.id"], name=op.f("fk_indicator_result_run_id_pipeline_run")
        ),
        sa.PrimaryKeyConstraint("indicator_id", "subject_key", name=op.f("pk_indicator_result")),
        comment="One Risk Indicator's result for one subject, from the latest pipeline run.",
    )
    for column in ("tender_id", "buyer_id", "supplier_id"):
        op.create_index(
            op.f(f"ix_indicator_result_{column}"),
            "indicator_result",
            [column],
            unique=False,
            postgresql_where=sa.text(f"{column} is not null"),
        )
    op.execute("alter table indicator_result enable row level security")

    op.create_table(
        "risk_score",
        sa.Column("subject_type", sa.Text(), nullable=False, comment="tender, buyer or supplier."),
        sa.Column(
            "subject_id",
            sa.Text(),
            nullable=False,
            comment="The Tender's, Buyer's or Supplier's id, as text.",
        ),
        sa.Column(
            "family",
            sa.Text(),
            nullable=False,
            comment="A Scheme Family, or composite for the weighted mean of the family scores.",
        ),
        sa.Column(
            "score",
            sa.Double(),
            nullable=True,
            comment="0 to 100, unrounded; null when there is no data.",
        ),
        sa.Column("coverage", sa.Double(), nullable=False, comment="0 to 1."),
        sa.Column(
            "weights_version",
            sa.Integer(),
            nullable=False,
            comment="The version of the weights: the indicator catalogue's.",
        ),
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "subject_type in ('tender', 'buyer', 'supplier')",
            name=op.f("ck_risk_score_subject_type"),
        ),
        sa.CheckConstraint(
            "family in ('restrictive_specification', 'collusion', 'connected_supplier', "
            "'price_anomaly', 'procedural_abuse', 'composite')",
            name=op.f("ck_risk_score_family"),
        ),
        sa.CheckConstraint("score between 0 and 100", name=op.f("ck_risk_score_score")),
        sa.CheckConstraint("coverage between 0 and 1", name=op.f("ck_risk_score_coverage")),
        sa.ForeignKeyConstraint(
            ["run_id"], ["pipeline_run.id"], name=op.f("fk_risk_score_run_id_pipeline_run")
        ),
        sa.PrimaryKeyConstraint("subject_type", "subject_id", "family", name=op.f("pk_risk_score")),
        comment="A Risk Score of a Tender, Buyer or Supplier, per Scheme Family and composite, "
        "from the latest pipeline run.",
    )
    op.create_index(
        op.f("ix_risk_score_ranking"),
        "risk_score",
        ["subject_type", "family", sa.text("score DESC NULLS LAST")],
        unique=False,
    )
    op.execute("alter table risk_score enable row level security")


def downgrade() -> None:
    op.drop_table("risk_score")
    op.drop_table("indicator_result")
