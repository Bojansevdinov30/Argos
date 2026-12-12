"""Generated demo data for the Risk Indicators whose real data Argos lacks.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "generated_signal",
        sa.Column(
            "signal",
            sa.Text(),
            nullable=False,
            comment="The generated Risk Indicator that reads it, e.g. generated_price_deviation.",
        ),
        sa.Column(
            "subject_key",
            sa.Text(),
            nullable=False,
            comment="The subject, keyed as the indicator's level keys it.",
        ),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column(
            "family", sa.Text(), nullable=False, comment="The Scheme Family of its indicator."
        ),
        sa.Column("value", sa.Numeric(), nullable=False, comment="The generated figure."),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The generated figures that explain the value.",
        ),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("generator_version", sa.Integer(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "level in ('lot', 'contract', 'buyer_supplier_pair')",
            name=op.f("ck_generated_signal_level"),
        ),
        sa.PrimaryKeyConstraint("signal", "subject_key", name=op.f("pk_generated_signal")),
        comment="Generated demo data for subjects whose real data Argos lacks: never read "
        "from e-nabavki, and labelled as generated wherever it is shown.",
    )
    op.execute("alter table generated_signal enable row level security")


def downgrade() -> None:
    op.drop_table("generated_signal")
