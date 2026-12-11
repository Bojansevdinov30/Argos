"""First schema.

Revision ID: 0001
Revises:
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Alembic's own bookkeeping table is in `public` too, where Supabase's Data API
    # could otherwise change it.
    op.execute("alter table alembic_version enable row level security")

    op.create_table(
        "pipeline_run",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pipeline_run")),
        comment="One run of the pipeline. Results will name the run that produced them.",
    )
    op.execute("alter table pipeline_run enable row level security")


def downgrade() -> None:
    op.drop_table("pipeline_run")
    op.execute("alter table alembic_version disable row level security")
