"""The Risk Indicator single_offer: a Lot that received only one offer.

Its formula, coverage rules and evidence are the written catalogue's
(docs/indicator-catalogue.md, `single_offer`), computed in one query so that the pipeline
makes no round trip per Lot:

1. The Lots: the union, by {notice_number}:{lot_number}, of the Awards with their
   Contracts and of the Lots of the Tenders whose notice number no other Tender has.
2. A Lot of a Tender run under an excluded Procedure Type gets no result: by its Contract
   records' Procedure Type when it has any, else by its Tender's. A null one excludes none.
3. A Lot without Contract records: no data (no_contract_record).
4. Its valid counts are the numbers of offers of at least 1; none: no data
   (offer_count_missing).
5. The offer count is the largest valid count.
6. Two or more Suppliers with an offer count of 1: no data
   (offer_count_contradicts_suppliers).
7. Else triggered at exactly 1 offer, not triggered at 2 or more.

The main row is the Lot's Contract record published first (nulls last), then the one with
the smallest id; the result's source is its page, or the Tender's page for a Lot without
Contract records. Each source holds the page and the snapshot's id: the API adds the
snapshot's fetch time and hash. A result counts for the Lot's Tender only, never for a
Buyer or Supplier.
"""

from pipeline.evidence import source

INDICATOR_ID = "single_offer"
NO_CONTRACT_RECORD = "no_contract_record"
OFFER_COUNT_MISSING = "offer_count_missing"
OFFER_COUNT_CONTRADICTS_SUPPLIERS = "offer_count_contradicts_suppliers"
EVIDENCE_FIELDS = (
    "notice_number",
    "lot_number",
    "lot_subject",
    "offer_count",
    "tender_id",
    "procedure_type",
    "offers_are_unit_prices",
    "contracts",
)

# Its parameters are bound by their names in the catalogue, the states by theirs.
RESULTS_QUERY = f"""
with award_row as (
    select c.notice_number, a.lot_number, a.subject, a.number_of_offers,
        a.offers_are_unit_prices, c.id as contract_id, c.supplier_id, c.procedure_type,
        c.is_framework_agreement, c.tender_id, c.published_at, c.portal_url, c.snapshot_id,
        row_number() over (
            partition by c.notice_number, a.lot_number
            order by c.published_at nulls last, c.id
        ) as place
    from award a
    join contract c on c.id = a.contract_id
),
award_lot as (
    select notice_number, lot_number,
        coalesce(bool_or(procedure_type = any(:excluded_procedure_types)), false) as excluded,
        max(number_of_offers) filter (where number_of_offers >= 1) as offer_count,
        count(distinct supplier_id) as suppliers,
        bool_or(offers_are_unit_prices) as offers_are_unit_prices,
        (array_agg(tender_id) filter (where tender_id is not null))[1] as tender_id,
        jsonb_agg(
            jsonb_build_object(
                'contract_id', contract_id,
                'supplier_id', supplier_id,
                'is_framework_agreement', is_framework_agreement,
                'number_of_offers', number_of_offers,
                'published_at', published_at,
                'source', {source("portal_url", "snapshot_id")}
            )
            order by place
        ) as contracts
    from award_row
    group by notice_number, lot_number
),
main_award_row as (
    select * from award_row where place = 1
),
tender_lot as (
    select t.notice_number, l.number as lot_number, l.subject, t.id as tender_id,
        t.procedure_type, t.portal_url, t.snapshot_id
    from lot l
    join tender t on t.id = l.tender_id
    where t.notice_number in (
        select notice_number from tender group by notice_number having count(*) = 1
    )
),
lot_result as (
    select
        coalesce(a.notice_number, t.notice_number) as notice_number,
        coalesce(a.lot_number, t.lot_number) as lot_number,
        a.offer_count,
        case
            when a.notice_number is null then '{NO_CONTRACT_RECORD}'
            when a.offer_count is null then '{OFFER_COUNT_MISSING}'
            when a.suppliers >= 2 and a.offer_count = 1 then '{OFFER_COUNT_CONTRADICTS_SUPPLIERS}'
        end as no_data_reason,
        coalesce(t.tender_id, a.tender_id) as tender_id,
        coalesce(m.subject, t.subject) as lot_subject,
        coalesce(m.procedure_type, t.procedure_type) as procedure_type,
        coalesce(a.offers_are_unit_prices, false) as offers_are_unit_prices,
        coalesce(a.contracts, '[]'::jsonb) as contracts,
        case
            when a.notice_number is null then {source("t.portal_url", "t.snapshot_id")}
            else {source("m.portal_url", "m.snapshot_id")}
        end as source
    from award_lot a
    full join tender_lot t on t.notice_number = a.notice_number and t.lot_number = a.lot_number
    left join main_award_row m on m.notice_number = a.notice_number and m.lot_number = a.lot_number
    where case
        when a.notice_number is not null then not a.excluded
        else not coalesce(t.procedure_type = any(:excluded_procedure_types), false)
    end
)
select
    notice_number || ':' || lot_number as subject_key,
    case
        when no_data_reason is not null then :no_data
        when offer_count = 1 then :triggered
        else :not_triggered
    end as state,
    offer_count as value,
    no_data_reason,
    tender_id,
    null::text as buyer_id,
    null::text as supplier_id,
    jsonb_build_object(
        'notice_number', notice_number,
        'lot_number', lot_number,
        'lot_subject', lot_subject,
        'offer_count', offer_count,
        'tender_id', tender_id,
        'procedure_type', procedure_type,
        'offers_are_unit_prices', offers_are_unit_prices,
        'contracts', contracts,
        'source', source
    ) as evidence
from lot_result
"""
