"""Scores of experimental models, such as the GNN's unexpected Award links.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_score",
        sa.Column("model", sa.Text(), nullable=False, comment="The model, e.g. gnn_award_link."),
        sa.Column(
            "subject_id",
            sa.Text(),
            nullable=False,
            comment="The subject, keyed as its level keys it: {buyer_id}:{supplier_id} for a pair.",
        ),
        sa.Column("subject_level", sa.Text(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("buyer_id", sa.Text(), nullable=False),
        sa.Column("supplier_id", sa.Text(), nullable=False),
        sa.Column(
            "score",
            sa.Double(),
            nullable=False,
            comment="0 to 1: the model's out-of-sample probability of the Award given the rest "
            "of the graph. Low is unexpected.",
        ),
        sa.Column(
            "rank_percentile",
            sa.Double(),
            nullable=False,
            comment="0 to 100: the share of the model's scored subjects that are more expected "
            "than this one. 100 is the most unexpected.",
        ),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The figures that explain the score, and the run's metrics under "
            "model_metrics.",
        ),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column(
            "data_version",
            sa.Text(),
            nullable=True,
            comment="The snapshot log's chain head (entry_hash) when the model read the data.",
        ),
        sa.Column(
            "code_version", sa.Text(), nullable=True, comment="The git commit the model ran from."
        ),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "subject_level in ('buyer_supplier_pair')", name=op.f("ck_model_score_subject_level")
        ),
        sa.CheckConstraint("score between 0 and 1", name=op.f("ck_model_score_score")),
        sa.CheckConstraint(
            "rank_percentile between 0 and 100", name=op.f("ck_model_score_rank_percentile")
        ),
        sa.ForeignKeyConstraint(
            ["buyer_id"], ["buyer.id"], name=op.f("fk_model_score_buyer_id_buyer")
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"], ["supplier.id"], name=op.f("fk_model_score_supplier_id_supplier")
        ),
        sa.PrimaryKeyConstraint("model", "subject_id", name=op.f("pk_model_score")),
        comment="A score of an experimental model for one subject, from its latest run: never "
        "a Risk Score, and shown as experimental wherever it is shown.",
    )
    op.create_index(op.f("ix_model_score_buyer_id"), "model_score", ["buyer_id"], unique=False)
    op.create_index(
        op.f("ix_model_score_supplier_id"), "model_score", ["supplier_id"], unique=False
    )
    op.execute("alter table model_score enable row level security")


def downgrade() -> None:
    op.drop_index(op.f("ix_model_score_supplier_id"), table_name="model_score")
    op.drop_index(op.f("ix_model_score_buyer_id"), table_name="model_score")
    op.drop_table("model_score")
