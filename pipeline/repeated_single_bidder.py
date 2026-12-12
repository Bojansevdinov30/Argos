"""The Risk Indicator repeated_single_bidder: a Supplier that won from one Buyer, again and
again, Tenders in which it was the only Bidder for at least one Lot.

Its formula, coverage rules and evidence are the written catalogue's
(docs/indicator-catalogue.md, `repeated_single_bidder`), computed in one query from the
Contracts and the `single_offer` results, which the engine writes first:

1. The window ends on the day the `contracts` kind is fetched through and spans
   `window_months` calendar months. While that kind has no final day there is no window,
   and no pair has a counted Tender.
2. A pair's Contracts in the window are those of its Buyer and Supplier whose day (of
   publication, or else of signing) falls in it.
3. Its Tenders are their distinct notice numbers. Each Tender's Lots are the Awards of the
   pair's Contracts, with their `single_offer` results; a Lot without one (an excluded
   Procedure Type) is left out. A Tender is single-offer when one of its Lots is
   triggered, unknown when none is but one has no data, competed when all are not
   triggered, and not counted without Lots. A pair without a counted Tender gets no result.
4. to 8. Triggered at `min_tenders` single-offer Tenders, whatever the coverage. Else no
   data when the unknown Tenders could reach it (offer_counts_unknown), or when the window
   is not fetched completely (contracts_not_fetched). Else not triggered.

The source is the latest-published Contract of the single-offer Tenders, or else of the
pair in the window. A result counts for its Buyer and its Supplier. The engine writes none
for a Supplier that may not receive a Risk Score.
"""

from pipeline import single_offer
from pipeline.evidence import source
from pipeline.fetched import fetched_sql
from scraper.kinds import CONTRACTS

INDICATOR_ID = "repeated_single_bidder"
OFFER_COUNTS_UNKNOWN = "offer_counts_unknown"
CONTRACTS_NOT_FETCHED = "contracts_not_fetched"
EVIDENCE_FIELDS = (
    "buyer_id",
    "buyer_name",
    "supplier_id",
    "supplier_name",
    "is_sole_trader",
    "window_start",
    "window_end",
    "contracts_fetched_completely",
    "single_offer_tenders",
    "unknown_tenders",
    "competed_tenders",
    "tenders",
    "unknown_notice_numbers",
)
DAYS = ("window_start", "window_end")

# How a pair's Tender is classified (Formula step 3).
_SINGLE_OFFER = single_offer.INDICATOR_ID
_UNKNOWN = "unknown"
_COMPETED = "competed"

# Its parameters are bound by their names in the catalogue, the states by theirs.
RESULTS_QUERY = f"""
with contracts_fetched as ({fetched_sql(CONTRACTS.name)}),
time_window as (
    select through as window_end,
        (through - make_interval(months => :window_months))::date + 1 as window_start,
        complete_from
    from contracts_fetched
    where through is not null
),
dated as (
    select c.*, coalesce((c.published_at at time zone 'Europe/Skopje')::date, c.signed_on) as day
    from contract c
),
pair_contract as (
    select d.id, d.notice_number, d.buyer_id, d.supplier_id, d.tender_id, d.published_at,
        d.portal_url, d.snapshot_id, d.day
    from dated d
    join time_window w on d.day between w.window_start and w.window_end
),
pair_lot as (
    select p.buyer_id, p.supplier_id, p.notice_number, a.lot_number, r.state
    from pair_contract p
    join award a on a.contract_id = p.id
    join indicator_result r on r.indicator_id = '{single_offer.INDICATOR_ID}'
        and r.subject_key = p.notice_number || ':' || a.lot_number
),
pair_tender as (
    select buyer_id, supplier_id, notice_number,
        case
            when bool_or(state = :triggered) then '{_SINGLE_OFFER}'
            when bool_or(state = :no_data) then '{_UNKNOWN}'
            else '{_COMPETED}'
        end as classification,
        array_agg(distinct lot_number order by lot_number) filter (where state = :triggered)
            as single_offer_lots
    from pair_lot
    group by buyer_id, supplier_id, notice_number
),
tender_contracts as (
    select buyer_id, supplier_id, notice_number,
        (array_agg(tender_id) filter (where tender_id is not null))[1] as tender_id,
        max(day) as latest_day,
        jsonb_agg(
            jsonb_build_object(
                'contract_id', id::text,
                'day', day,
                'source', {source("portal_url", "snapshot_id")}
            )
            order by day desc, id
        ) as contracts
    from pair_contract
    group by buyer_id, supplier_id, notice_number
),
pair as (
    select t.buyer_id, t.supplier_id,
        count(*) filter (where t.classification = '{_SINGLE_OFFER}') as single_offer_tenders,
        count(*) filter (where t.classification = '{_UNKNOWN}') as unknown_tenders,
        count(*) filter (where t.classification = '{_COMPETED}') as competed_tenders,
        coalesce(
            jsonb_agg(
                jsonb_build_object(
                    'notice_number', t.notice_number,
                    'tender_id', c.tender_id,
                    'single_offer_lots', to_jsonb(t.single_offer_lots),
                    'contracts', c.contracts
                )
                order by c.latest_day desc, t.notice_number collate "C" desc
            ) filter (where t.classification = '{_SINGLE_OFFER}'),
            '[]'::jsonb
        ) as tenders,
        coalesce(
            jsonb_agg(t.notice_number order by t.notice_number collate "C") filter (
                where t.classification = '{_UNKNOWN}'
            ),
            '[]'::jsonb
        ) as unknown_notice_numbers
    from pair_tender t
    join tender_contracts c using (buyer_id, supplier_id, notice_number)
    group by t.buyer_id, t.supplier_id
),
main_contract as (
    select distinct on (p.buyer_id, p.supplier_id) p.buyer_id, p.supplier_id, p.portal_url,
        p.snapshot_id
    from pair_contract p
    left join pair_tender t using (buyer_id, supplier_id, notice_number)
    order by p.buyer_id, p.supplier_id, coalesce(t.classification = '{_SINGLE_OFFER}', false) desc,
        p.published_at desc nulls last, p.id
),
pair_result as (
    select p.*, w.window_start, w.window_end,
        w.complete_from <= w.window_start as fetched_completely,
        case
            when p.single_offer_tenders >= :min_tenders then null
            when p.single_offer_tenders + p.unknown_tenders >= :min_tenders
                then '{OFFER_COUNTS_UNKNOWN}'
            when not w.complete_from <= w.window_start then '{CONTRACTS_NOT_FETCHED}'
        end as no_data_reason
    from pair p
    cross join time_window w
)
select
    p.buyer_id || ':' || p.supplier_id as subject_key,
    case
        when p.no_data_reason is not null then :no_data
        when p.single_offer_tenders >= :min_tenders then :triggered
        else :not_triggered
    end as state,
    p.single_offer_tenders as value,
    p.no_data_reason,
    null::uuid as tender_id,
    p.buyer_id,
    p.supplier_id,
    jsonb_build_object(
        'buyer_id', p.buyer_id,
        'buyer_name', b.name,
        'supplier_id', p.supplier_id,
        'supplier_name', s.name,
        'is_sole_trader', s.is_sole_trader,
        'window_start', p.window_start,
        'window_end', p.window_end,
        'contracts_fetched_completely', p.fetched_completely,
        'single_offer_tenders', p.single_offer_tenders,
        'unknown_tenders', p.unknown_tenders,
        'competed_tenders', p.competed_tenders,
        'tenders', p.tenders,
        'unknown_notice_numbers', p.unknown_notice_numbers,
        'source', {source("m.portal_url", "m.snapshot_id")}
    ) as evidence
from pair_result p
join buyer b on b.id = p.buyer_id
join supplier s on s.id = p.supplier_id
join main_contract m on m.buyer_id = p.buyer_id and m.supplier_id = p.supplier_id
"""
