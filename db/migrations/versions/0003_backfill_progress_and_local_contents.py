"""Backfill progress, and snapshot contents kept on the machine that fetched them.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONTENT_BEFORE = "The response body, byte for byte."
_CONTENT_AFTER = (
    "The response body, byte for byte. Null when the database was at its size budget: the "
    "body is then kept, under content_hash, in the local snapshot store of the machine that "
    "fetched it (ADR-0005)."
)


def upgrade() -> None:
    op.alter_column(
        "snapshot",
        "content",
        existing_type=sa.LargeBinary(),
        nullable=True,
        comment=_CONTENT_AFTER,
        existing_comment=_CONTENT_BEFORE,
    )

    op.create_table(
        "backfill_window",
        sa.Column("kind", sa.Text(), nullable=False, comment="The record kind, such as notices."),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column(
            "records", sa.Integer(), nullable=False, comment="The records the portal listed."
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When the window's list pages and detail records were all in the snapshot log.",
        ),
        sa.PrimaryKeyConstraint("kind", "first_day", "last_day", name=op.f("pk_backfill_window")),
        comment="A window of one record kind that a backfill fetched completely.",
    )
    op.execute("alter table backfill_window enable row level security")

    op.create_table(
        "backfill_total",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("records", sa.Integer(), nullable=False, comment="The records the portal lists."),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("kind", "year", name=op.f("pk_backfill_total")),
        comment="How many records of one kind the portal lists for one year.",
    )
    op.execute("alter table backfill_total enable row level security")


def downgrade() -> None:
    op.drop_table("backfill_total")
    op.drop_table("backfill_window")
    # Fails while any snapshot's content is kept locally: bring those contents back first.
    op.alter_column(
        "snapshot",
        "content",
        existing_type=sa.LargeBinary(),
        nullable=False,
        comment=_CONTENT_BEFORE,
        existing_comment=_CONTENT_AFTER,
    )
