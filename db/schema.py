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
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB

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
        comment="Curated ID, built from the normalised name and address; from the name alone "
        "for a Buyer that only the Direct Purchases list names.",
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

supplier = Table(
    "supplier",
    metadata,
    Column(
        "id",
        Text,
        primary_key=True,
        comment="The ЕМБС (7 digits). A party without one: 'x-' and the registration number "
        "its record gives, or else 'n-' and a digest of its name. A number that could be a "
        "person's ЕМБГ is never used.",
    ),
    Column("name", Text, nullable=False, comment="The latest spelling seen."),
    Column(
        "edb",
        Text,
        comment="ЕДБ, the tax number, as the portal gives it; null where it could be a "
        "person's ЕМБГ.",
    ),
    Column("address", Text),
    Column("city", Text),
    Column("is_sole_trader", Boolean, nullable=False, comment="Трговец поединец, by its name."),
    Column(
        "is_foreign",
        Boolean,
        nullable=False,
        comment="The Bidder list says it is not domestic; where no list says, it has a "
        "registration number that is not an ЕМБС. Not knowing is not foreign.",
    ),
    Column(
        "first_seen",
        Date,
        comment="When a Contract record, Direct Purchase or Contract concluded under a "
        "framework agreement naming it was first published.",
    ),
    comment="A Bidder or Supplier: every party a Contract record names, whether or not it "
    "won an Award, and every Supplier the Direct Purchases list names by its ЕМБС.",
)

supplier_alias = Table(
    "supplier_alias",
    metadata,
    Column("supplier_id", Text, ForeignKey("supplier.id", ondelete="CASCADE"), primary_key=True),
    Column("name", Text, primary_key=True),
    comment="Every spelling of a Supplier's name that the Contract records and the Direct "
    "Purchases list use.",
)

contract = Table(
    "contract",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the Contract's record."),
    Column("notice_number", Text, nullable=False, index=True, comment="The Tender's notice."),
    Column(
        "tender_id",
        Uuid,
        ForeignKey("tender.id"),
        index=True,
        comment="The one Tender with that notice number; null until Argos has it.",
    ),
    Column("buyer_id", Text, ForeignKey("buyer.id"), nullable=False, index=True),
    Column("supplier_id", Text, ForeignKey("supplier.id"), nullable=False, index=True),
    Column("subject", Text, nullable=False),
    Column(
        "procedure_type",
        Text,
        comment="Its Tender's Procedure Type: the portal's code, as notices give it (e.g. "
        "Open); in the record's words where Argos knows no code for it.",
    ),
    Column("contract_number", Text, comment="The Buyer's own number for it."),
    Column("signed_on", Date),
    Column("published_at", DateTime(timezone=True)),
    Column("value_with_vat", Numeric(18, 2), comment="Denars."),
    Column(
        "value_without_vat",
        Numeric(18, 2),
        comment="Denars. For a framework agreement, its ceiling.",
    ),
    Column("is_framework_agreement", Boolean, nullable=False),
    Column(
        "duration_months",
        Integer,
        comment="The duration as signed, in months; with duration_days, starts_on and "
        "ends_on, as much of it as the record gives.",
    ),
    Column("duration_days", Integer, comment="The duration as signed, in days."),
    Column("starts_on", Date, comment="The first day of the duration as signed."),
    Column("ends_on", Date, comment="The last day of the duration as signed."),
    Column(
        "realization_report_ids",
        postgresql.ARRAY(Uuid),  # Not the generic ARRAY: its && (overlap) finds the links
        nullable=False,
        server_default=text("'{}'"),
        comment="The portal's ids of the realized-Contract reports the record links to.",
    ),
    Column(
        "bidders_exact_per_lot",
        Boolean,
        nullable=False,
        comment="True when the record says the Tender is undivided, so its Bidders bid for "
        "its one Lot. "
        "Otherwise the portal lists Bidders without saying which Lots they bid for.",
    ),
    Column("portal_url", Text, nullable=False, comment="The Contract's page on e-nabavki."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot this row was read from.",
    ),
    Index("ix_contract_realization_report_ids", "realization_report_ids", postgresql_using="gin"),
    comment="The agreement a Buyer and a Supplier signed after one or more Awards.",
)

award = Table(
    "award",
    metadata,
    Column("contract_id", Uuid, ForeignKey("contract.id", ondelete="CASCADE"), primary_key=True),
    Column("lot_number", Integer, primary_key=True),
    Column("subject", Text, nullable=False, comment="The Lot's subject."),
    Column("number_of_offers", Integer),
    Column("highest_offer", Numeric(18, 2), comment="Denars without VAT; null when unknown."),
    Column("lowest_offer", Numeric(18, 2), comment="Denars without VAT; null when unknown."),
    Column(
        "offers_are_unit_prices",
        Boolean,
        nullable=False,
        comment="The highest and lowest offer look like prices per unit, not for the Lot: "
        "the highest is under 1% of the Lot's share of the Contract's value without VAT.",
    ),
    comment="The Award of one Lot to a Contract's Supplier, with the Lot's Offers in figures.",
)

bidder = Table(
    "bidder",
    metadata,
    Column("contract_id", Uuid, ForeignKey("contract.id", ondelete="CASCADE"), primary_key=True),
    Column("supplier_id", Text, ForeignKey("supplier.id"), primary_key=True, index=True),
    Column(
        "role",
        Text,
        primary_key=True,
        comment="bidder: in the record's list of Bidders. group_member: in the Supplier's "
        "joint Offer. subcontractor: named by the Supplier.",
    ),
    CheckConstraint("role in ('bidder', 'group_member', 'subcontractor')", name="role"),
    comment="A party in a Contract's Tender: a Bidder, a member of the Supplier's joint "
    "Offer, or a subcontractor.",
)

offer = Table(
    "offer",
    metadata,
    Column("contract_id", Uuid, primary_key=True),
    Column("lot_number", Integer, primary_key=True),
    Column("supplier_id", Text, ForeignKey("supplier.id"), primary_key=True, index=True),
    Column("price", Numeric(18, 2), nullable=False, comment="Denars without VAT."),
    Column(
        "source",
        Text,
        nullable=False,
        comment="How the price is known. only_offer: the Lot's one Offer. equal_offers: the "
        "Lot's highest and lowest offer are equal. contract_value: the Contract's value "
        "without VAT matches it, alone or as the one sum of a highest or lowest offer per "
        "Lot. other_of_two: the other Offer of a two-Offer Lot whose Supplier's is known.",
    ),
    ForeignKeyConstraint(
        ["contract_id", "lot_number"],
        ["award.contract_id", "award.lot_number"],
        ondelete="CASCADE",
    ),
    CheckConstraint(
        "source in ('only_offer', 'equal_offers', 'contract_value', 'other_of_two')",
        name="source",
    ),
    comment="One Bidder's Offer for a Lot, only where its price is known.",
)

annex = Table(
    "annex",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the Annex's record."),
    Column(
        "contract_id",
        Uuid,
        ForeignKey("contract.id"),
        index=True,
        comment="The Contract it changes; null until Argos has that Contract.",
    ),
    Column("notice_number", Text, nullable=False, index=True, comment="The Tender's notice."),
    Column("published_at", DateTime(timezone=True)),
    Column(
        "old_value_with_vat",
        Numeric(18, 2),
        comment="Denars: the Contract's value before this Annex, which an earlier Annex may "
        "have set.",
    ),
    Column("new_value_with_vat", Numeric(18, 2), comment="Denars: the value this Annex sets."),
    Column(
        "value_increase_percent",
        Numeric(12, 2),
        comment="How much the new value is above the old one, in percent of the old one; "
        "negative for a cut.",
    ),
    Column("changes_duration", Boolean, nullable=False, comment="The record says it does."),
    Column(
        "duration_months",
        Integer,
        comment="The duration this Annex sets, in months; with duration_days, starts_on and "
        "ends_on, as the Buyer entered it. Some Buyers enter only the extension.",
    ),
    Column("duration_days", Integer, comment="The duration this Annex sets, in days."),
    Column("starts_on", Date, comment="The first day of the duration this Annex sets."),
    Column("ends_on", Date, comment="The last day of the duration this Annex sets."),
    Column(
        "duration_change_months",
        Integer,
        comment="How many months longer the Contract runs than it did as signed, where the "
        "Annex and the Contract both give the duration in months but not both an end date. "
        "Null when the Annex gives no more months than the Contract had: it then most "
        "likely gives only the extension. Null too for an Annex that says it doesn't change "
        "the duration.",
    ),
    Column(
        "duration_change_days",
        Integer,
        comment="How many days later the Contract ends than it did as signed, where both "
        "give an end date (negative when earlier). Else, where both give the duration in "
        "days but not both in months, how many days longer it runs, if it runs longer. Null "
        "for an Annex that says it doesn't change the duration.",
    ),
    Column(
        "legal_ground_codes",
        ARRAY(Integer),
        nullable=False,
        comment="The portal's codes for the legal grounds the Annex names.",
    ),
    Column(
        "legal_grounds",
        ARRAY(Text),
        nullable=False,
        comment="Those grounds in the law's words, in the same order.",
    ),
    Column("reason", Text, comment="The Buyer's reason for the Annex, in its words."),
    Column("portal_url", Text, nullable=False, comment="The Annex's page on e-nabavki."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot this row was read from.",
    ),
    comment="A change to a signed Contract's value, duration or terms.",
)

realized_contract = Table(
    "realized_contract",
    metadata,
    Column(
        "id",
        Uuid,
        primary_key=True,
        comment="The portal's id for the report: its page's, and the one Contract records link to.",
    ),
    Column(
        "contract_id",
        Uuid,
        ForeignKey("contract.id"),
        index=True,
        comment="The Contract it reports on; null until Argos has it (see linked_by).",
    ),
    Column(
        "linked_by",
        Text,
        comment="How the Contract was found: contract_record, the one Contract whose record "
        "links to the report; or notice_lots_supplier, for a report no Contract record links "
        "to, the one Contract with its notice number, its Lots and its Supplier's name. Null "
        "while it has no Contract.",
    ),
    Column("notice_number", Text, nullable=False, index=True, comment="The Tender's notice."),
    Column("supplier_name", Text, comment="The Supplier, as the record names it."),
    Column(
        "lot_numbers",
        ARRAY(Integer),
        nullable=False,
        comment="The Lots its Contract covers; empty for an undivided Tender.",
    ),
    Column(
        "contract_value_with_vat",
        Numeric(18, 2),
        comment="Denars: the Contract's value as the record gives it, after any Annexes.",
    ),
    Column("realized_value_with_vat", Numeric(18, 2), comment="Denars, as the Buyer reported."),
    Column(
        "paid_value_with_vat",
        Numeric(18, 2),
        comment="Denars, as the Buyer reported. Some report 0 paid of an amount realized.",
    ),
    Column(
        "extent",
        Text,
        comment="How far it was realized: full, partial or not_realized, as the Buyer reported; "
        "null for any other answer.",
    ),
    Column("published_at", DateTime(timezone=True)),
    Column("portal_url", Text, nullable=False, comment="The report's page on e-nabavki."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot this row was read from.",
    ),
    CheckConstraint("extent in ('full', 'partial', 'not_realized')", name="extent"),
    CheckConstraint("linked_by in ('contract_record', 'notice_lots_supplier')", name="linked_by"),
    comment="A Buyer's report of how far a Contract was realized and paid.",
)

cancellation = Table(
    "cancellation",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the cancellation."),
    Column(
        "tender_id",
        Uuid,
        ForeignKey("tender.id"),
        index=True,
        comment="The Tender it cancels, wholly or in some Lots; null until Argos has it.",
    ),
    Column("notice_number", Text, nullable=False, index=True, comment="The Tender's notice."),
    Column("published_at", DateTime(timezone=True)),
    Column(
        "reason_code",
        Integer,
        comment="The portal's code for the reason. Code 10, cancelled by the State Appeals "
        "Commission, is an appeal outcome: part of the appeals validation label (ADR-0003), "
        "it must never feed a Risk Indicator.",
    ),
    Column("reason", Text, comment="The reason, in the portal's words."),
    Column("explanation", Text, comment="The Buyer's explanation, where it gave one."),
    Column(
        "cancels_some_lots",
        Boolean,
        nullable=False,
        comment="Only some of the Tender's Lots are cancelled. The portal doesn't say which.",
    ),
    Column("portal_url", Text, nullable=False, comment="The cancellation's page on e-nabavki."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot (a page of the cancellations list) this row was read from.",
    ),
    comment="The cancellation of a Tender, or of some of its Lots.",
)

direct_purchase = Table(
    "direct_purchase",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the row that reports it."),
    Column(
        "buyer_id",
        Text,
        ForeignKey("buyer.id"),
        nullable=False,
        index=True,
        comment="The Buyer that a Tender or Contract names by the row's name, where exactly "
        "one does; else a Buyer known by that name alone.",
    ),
    Column(
        "supplier_id",
        Text,
        ForeignKey("supplier.id"),
        index=True,
        comment="The Supplier, by the ЕМБС the row gives; null where it gives none, as for a "
        "Supplier who may be a natural person.",
    ),
    Column("subject", Text),
    Column("contract_type", Text, comment="Goods, Services or Works."),
    Column(
        "service_category",
        Text,
        comment="For special services, their category as the portal names it, e.g. Hotel and "
        "catering services.",
    ),
    Column("purchased_on", Date, comment="The day of the purchase's contract."),
    Column("published_at", DateTime(timezone=True), comment="When the Buyer reported it."),
    Column("value_with_vat", Numeric(18, 2), comment="Denars. The row gives no value without VAT."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot (a page of the Direct Purchases list) this row was read from.",
    ),
    comment="A purchase below the threshold at which the procurement law applies, which a "
    "Buyer reports quarterly. Not a Tender: it has no notice, Offers or Lots.",
)

call_off = Table(
    "call_off",
    metadata,
    Column("id", Uuid, primary_key=True, comment="The portal's id for the row that reports it."),
    Column(
        "buyer_id",
        Text,
        ForeignKey("buyer.id"),
        nullable=False,
        index=True,
        comment="The Buyer that a Tender or Contract names by the row's name, where exactly "
        "one does; else a Buyer known by that name alone. It need not be the framework "
        "agreement's Buyer.",
    ),
    Column(
        "supplier_id",
        Text,
        ForeignKey("supplier.id"),
        index=True,
        comment="The Supplier, by the ЕМБС the row gives; null where it gives none.",
    ),
    Column(
        "framework_agreement_id",
        Uuid,
        ForeignKey("contract.id"),
        index=True,
        comment="The framework agreement's Contract, the record the portal links the row to; "
        "null until Argos has that record.",
    ),
    Column("notice_number", Text, comment="The framework agreement's notice, as the row names it."),
    Column("subject", Text),
    Column("contract_type", Text, comment="Goods, Services or Works."),
    Column("signed_on", Date, comment="The day the contract was concluded."),
    Column("published_at", DateTime(timezone=True), comment="When the Buyer reported it."),
    Column("value_with_vat", Numeric(18, 2), comment="Denars. The row gives no value without VAT."),
    Column(
        "snapshot_id",
        BigInteger,
        ForeignKey("snapshot.id"),
        nullable=False,
        comment="The snapshot (a page of the Direct Purchases list) this row was read from.",
    ),
    comment="A Contract concluded under a framework agreement, as the Buyer reports it "
    "quarterly in the Direct Purchases list. Neither a Direct Purchase nor a Tender.",
)

# Risk Indicators and Risk Scores (docs/indicator-catalogue.md). Only the latest pipeline
# run's rows are kept: each run replaces them in the transaction that writes its own.
indicator_result = Table(
    "indicator_result",
    metadata,
    Column(
        "indicator_id", Text, primary_key=True, comment="The Risk Indicator, e.g. single_offer."
    ),
    Column(
        "subject_key",
        Text,
        primary_key=True,
        comment="The subject the result is about, keyed as its level keys it: "
        "{notice_number}:{lot_number} for a Lot, the Contract's id for a Contract, "
        "{buyer_id}:{supplier_id} for a Buyer–Supplier pair.",
    ),
    Column("family", Text, nullable=False, comment="The Risk Indicator's Scheme Family."),
    Column("level", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("value", Numeric, comment="The indicator's own figure; null when it can't be computed."),
    Column("is_absolute", Boolean, nullable=False, comment="Absolute, not peer-relative."),
    Column(
        "has_data",
        Boolean,
        nullable=False,
        comment="The coverage flag: true for data, false for no data.",
    ),
    Column("no_data_reason", Text, comment="Why there is no data: a code of the indicator's."),
    Column(
        "tender_id",
        Uuid,
        comment="The Tender the result counts for, if any. No foreign key: the normaliser may "
        "remove a Tender before the run replaces the results that name it.",
    ),
    Column("buyer_id", Text, comment="The Buyer the result counts for, if any."),
    Column(
        "supplier_id",
        Text,
        comment="The Supplier the result counts for, if any: only one that may receive a "
        "Risk Score.",
    ),
    Column(
        "evidence",
        JSONB,
        nullable=False,
        comment="The indicator's own evidence fields. Each source in it holds the page's "
        "portal_url and its snapshot_id; the snapshot gives the fetch time and hash, and the "
        "code catalogue the sentence.",
    ),
    Column("run_id", BigInteger, ForeignKey("pipeline_run.id"), nullable=False),
    Column("catalogue_version", Integer, nullable=False),
    CheckConstraint("level in ('lot', 'contract', 'buyer_supplier_pair')", name="level"),
    CheckConstraint("state in ('triggered', 'not_triggered', 'no_data')", name="state"),
    CheckConstraint("has_data = (state <> 'no_data')", name="has_data"),
    CheckConstraint("(no_data_reason is null) = has_data", name="no_data_reason"),
    Index(
        "ix_indicator_result_tender_id",
        "tender_id",
        postgresql_where=text("tender_id is not null"),
    ),
    Index(
        "ix_indicator_result_buyer_id",
        "buyer_id",
        postgresql_where=text("buyer_id is not null"),
    ),
    Index(
        "ix_indicator_result_supplier_id",
        "supplier_id",
        postgresql_where=text("supplier_id is not null"),
    ),
    comment="One Risk Indicator's result for one subject, from the latest pipeline run.",
)

risk_score = Table(
    "risk_score",
    metadata,
    Column("subject_type", Text, primary_key=True, comment="tender, buyer or supplier."),
    Column(
        "subject_id",
        Text,
        primary_key=True,
        comment="The Tender's, Buyer's or Supplier's id, as text.",
    ),
    Column(
        "family",
        Text,
        primary_key=True,
        comment="A Scheme Family, or composite for the weighted mean of the family scores.",
    ),
    Column("score", Double, comment="0 to 100, unrounded; null when there is no data."),
    Column("coverage", Double, nullable=False, comment="0 to 1."),
    Column(
        "weights_version",
        Integer,
        nullable=False,
        comment="The version of the weights: the indicator catalogue's.",
    ),
    Column("run_id", BigInteger, ForeignKey("pipeline_run.id"), nullable=False),
    CheckConstraint("subject_type in ('tender', 'buyer', 'supplier')", name="subject_type"),
    CheckConstraint(
        "family in ('restrictive_specification', 'collusion', 'connected_supplier', "
        "'price_anomaly', 'procedural_abuse', 'composite')",
        name="family",
    ),
    CheckConstraint("score between 0 and 100", name="score"),
    CheckConstraint("coverage between 0 and 1", name="coverage"),
    comment="A Risk Score of a Tender, Buyer or Supplier, per Scheme Family and composite, "
    "from the latest pipeline run.",
)
# The ranked lists: subjects of one type by one family's (or the composite's) score, highest
# first, those without data last.
Index(
    "ix_risk_score_ranking",
    risk_score.c.subject_type,
    risk_score.c.family,
    risk_score.c.score.desc().nulls_last(),
)

# Generated demo data (docs/indicator-catalogue.md, "Generated signals"). The organisers of
# the AJ HACK allow generated data where the real data isn't available or would take too
# long to fetch. It is kept here, apart from every table read from e-nabavki, and the
# Risk Indicators that read it say so wherever they are shown.
generated_signal = Table(
    "generated_signal",
    metadata,
    Column(
        "signal",
        Text,
        primary_key=True,
        comment="The generated Risk Indicator that reads it, e.g. generated_price_deviation.",
    ),
    Column(
        "subject_key",
        Text,
        primary_key=True,
        comment="The subject, keyed as the indicator's level keys it.",
    ),
    Column("level", Text, nullable=False),
    Column("family", Text, nullable=False, comment="The Scheme Family of its indicator."),
    Column("value", Numeric, nullable=False, comment="The generated figure."),
    Column(
        "evidence",
        JSONB,
        nullable=False,
        comment="The generated figures that explain the value.",
    ),
    Column("seed", Integer, nullable=False),
    Column("generator_version", Integer, nullable=False),
    Column("generated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("level in ('lot', 'contract', 'buyer_supplier_pair')", name="level"),
    comment="Generated demo data for subjects whose real data Argos lacks: never read from "
    "e-nabavki, and labelled as generated wherever it is shown.",
)

# Outputs of experimental models (pipeline/gnn), kept apart from indicator_result: a model's
# score is not a Risk Indicator result and does not count for any Risk Score.
model_score = Table(
    "model_score",
    metadata,
    Column("model", Text, primary_key=True, comment="The model, e.g. gnn_award_link."),
    Column(
        "subject_id",
        Text,
        primary_key=True,
        comment="The subject, keyed as its level keys it: {buyer_id}:{supplier_id} for a pair.",
    ),
    Column("subject_level", Text, nullable=False),
    Column("model_version", Text, nullable=False),
    Column("buyer_id", Text, ForeignKey("buyer.id"), nullable=False, index=True),
    Column("supplier_id", Text, ForeignKey("supplier.id"), nullable=False, index=True),
    Column(
        "score",
        Double,
        nullable=False,
        comment="0 to 1: the model's out-of-sample probability of the Award given the rest of "
        "the graph. Low is unexpected.",
    ),
    Column(
        "rank_percentile",
        Double,
        nullable=False,
        comment="0 to 100: the share of the model's scored subjects that are more expected "
        "than this one. 100 is the most unexpected.",
    ),
    Column(
        "evidence",
        JSONB,
        nullable=False,
        comment="The figures that explain the score, and the run's metrics under model_metrics.",
    ),
    Column("seed", Integer, nullable=False),
    Column(
        "data_version",
        Text,
        comment="The snapshot log's chain head (entry_hash) when the model read the data.",
    ),
    Column("code_version", Text, comment="The git commit the model ran from."),
    Column("computed_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("subject_level in ('buyer_supplier_pair')", name="subject_level"),
    CheckConstraint("score between 0 and 1", name="score"),
    CheckConstraint("rank_percentile between 0 and 100", name="rank_percentile"),
    comment="A score of an experimental model for one subject, from its latest run: never a "
    "Risk Score, and shown as experimental wherever it is shown.",
)
