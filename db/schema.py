"""The shared schema, as SQLAlchemy Core tables.

Alembic migrations in db/migrations create these tables: keep the two in step, and
check with `uv run alembic check`. Every table is in the `public` schema, which
Supabase exposes through its Data API, so every migration that creates a table also
enables row level security on it (tests/test_migrations.py checks this).
"""

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    Table,
    Text,
    Uuid,
)

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

pipeline_run = Table(
    "pipeline_run",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    comment="One run of the pipeline. Results will name the run that produced them.",
)

# The snapshot log (ADR-0002). The first migration that creates it also makes the
# database refuse every UPDATE, DELETE and TRUNCATE on it.
snapshot = Table(
    "snapshot",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("source", Text, nullable=False, comment="The public source, such as e-nabavki."),
    Column("url", Text, nullable=False, index=True),
    Column("request_body", Text, nullable=False, comment="The body sent; empty for a GET."),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column(
        "content",
        LargeBinary,
        comment="The response body, byte for byte. Null when the database was at its size "
        "budget: the body is then kept, under content_hash, in the local snapshot store of "
        "the machine that fetched it (ADR-0005).",
    ),
    Column("content_hash", Text, nullable=False, comment="SHA-256 of content, in hex."),
    Column(
        "previous_hash",
        Text,
        nullable=False,
        unique=True,
        comment="entry_hash of the entry before this one; 64 zeros for the first entry.",
    ),
    Column(
        "entry_hash",
        Text,
        nullable=False,
        unique=True,
        comment="SHA-256 over this entry's fields, content_hash and previous_hash.",
    ),
    Column(
        "supersedes",
        BigInteger,
        ForeignKey("snapshot.id"),
        unique=True,
        comment="The entry this one supersedes: an earlier, different response to the "
        "same request.",
    ),
    # Finds the earlier responses to a request. A hash index, because a request body
    # can be longer than a btree index entry may be.
    Index("ix_snapshot_request_body", "request_body", postgresql_using="hash"),
    comment="Every raw response from a public source, append-only and hash-chained (ADR-0002).",
)

# A backfill's progress: what it has fetched completely, and how much there is.
backfill_window = Table(
    "backfill_window",
    metadata,
    Column("kind", Text, primary_key=True, comment="The record kind, such as notices."),
    Column("first_day", Date, primary_key=True),
    Column("last_day", Date, primary_key=True),
    Column("records", Integer, nullable=False, comment="The records the portal listed."),
    Column(
        "completed_at",
        DateTime(timezone=True),
        nullable=False,
        comment="When the window's list pages and detail records were all in the snapshot log.",
    ),
    comment="A window of one record kind that a backfill fetched completely.",
)

backfill_total = Table(
    "backfill_total",
    metadata,
    Column("kind", Text, primary_key=True),
    Column("year", Integer, primary_key=True),
    Column("records", Integer, nullable=False, comment="The records the portal lists."),
    Column("counted_at", DateTime(timezone=True), nullable=False),
    comment="How many records of one kind the portal lists for one year.",
)

# Core tables: what the normaliser makes of the snapshots. Contact persons and other
# personal contact data never reach them (ADR-0004).
buyer = Table(
    "buyer",
    metadata,
    Column(
        "id",
        Text,
        primary_key=True,
        comment="Curated ID, built from the normalised name and address.",
    ),
    Column("name", Text, nullable=False, comment="The latest spelling seen."),
    Column("address", Text),
    Column("city", Text),
    Column("category", Text, comment="The kind of institution, as the portal words it."),
    comment="A public institution that runs Tenders and signs their Contracts.",
)

tender = Table(
    "tender",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the notice."),
    Column("notice_number", Text, nullable=False, index=True),
    Column("buyer_id", Text, ForeignKey("buyer.id"), nullable=False, index=True),
    Column("subject", Text, nullable=False),
    Column("procedure_type", Text, nullable=False, comment="The portal's code, e.g. Open."),
    Column("contract_type", Text, comment="Goods, Services or Works."),
    Column("cpv_codes", ARRAY(Text), nullable=False, comment="Main CPV codes first."),
    Column(
        "estimated_value",
        Numeric(18, 2),
        comment="Denars without VAT; only when the Buyer published it.",
    ),
    Column("published_at", DateTime(timezone=True)),
    Column("bid_deadline", DateTime(timezone=True)),
    Column("is_divided", Boolean, nullable=False, comment="Divided into Lots."),
    Column("has_e_auction", Boolean, nullable=False),
    Column("is_framework_agreement", Boolean, nullable=False),
    Column("portal_url", Text, nullable=False, comment="The notice's page on e-nabavki."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot this row was read from.",
    ),
    comment="One procurement run, published under a notice number.",
)

lot = Table(
    "lot",
    metadata,
    Column("tender_id", Uuid, ForeignKey("tender.id", ondelete="CASCADE"), primary_key=True),
    Column("number", Integer, primary_key=True),
    Column("subject", Text, nullable=False),
    comment="A separately awarded part of a Tender. An undivided Tender has exactly one.",
)
