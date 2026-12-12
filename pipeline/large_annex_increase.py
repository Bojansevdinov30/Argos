"""The Risk Indicator large_annex_increase: a Contract whose value rose a lot through its
Annexes.

Its formula, coverage rules and evidence are the written catalogue's
(docs/indicator-catalogue.md, `large_annex_increase`), computed in one query:

1. A Contract's Annexes are the `annex` rows linked to it.
2. An Annex is usable when its value before is above 0 and its value after is known.
3. The usable Annexes are ordered by publication, then id. Two or more of them with one
   lacking a publication date: no data (annex_order_unknown).
4. The increase is from the first usable Annex's value before to the last one's value
   after, in percent of the value before, rounded half to even to two decimals as
   `pipeline/annexes.py` rounds an Annex's own figure. With no usable Annex it is 0.00.
5. Triggered at `min_increase_percent` or more, whatever the coverage.
6. Else the first day an Annex could exist is the earlier of the signing day and the
   publication day; neither: no data (contract_date_missing).
7. An unusable Annex: no data (annex_value_missing).
8. The `annexes` kind not fetched completely from that day on: no data
   (annexes_not_fetched).
9. Else not triggered: a Contract with no Annex at all included.

The source is the last usable Annex's page, or the Contract's. The Annexes' free-text
reason is never read: it could name a person. A result counts for the Contract's Tender
only, never for its Buyer or Supplier.
"""

from pipeline.evidence import source
from pipeline.fetched import fetched_sql
from scraper.kinds import ANNEXES

INDICATOR_ID = "large_annex_increase"
ANNEX_ORDER_UNKNOWN = "annex_order_unknown"
CONTRACT_DATE_MISSING = "contract_date_missing"
ANNEX_VALUE_MISSING = "annex_value_missing"
ANNEXES_NOT_FETCHED = "annexes_not_fetched"
EVIDENCE_FIELDS = (
    "contract_id",
    "contract_label",
    "notice_number",
    "tender_id",
    "is_framework_agreement",
    "contract_value_with_vat",
    "value_before",
    "value_now",
    "increase_percent",
    "largest_single_increase_percent",
    "annex_count",
    "annexes",
    "annexes_fetched_through",
)

# The formula order of a Contract's Annexes, and its reverse.
_FIRST = "published_at, id"
_LAST = "published_at desc nulls first, id desc"

# The increase in percent, rounded half to even to two decimals: Python's Decimal.quantize,
# as pipeline/annexes.py rounds. Postgres's round() rounds halves away from zero.
_RAW = "((value_now - value_before) / value_before * 100)"
_INCREASE = f"""round(case
    when mod({_RAW} * 100, 1) in (0.5, -0.5)
        then (trunc({_RAW} * 100)
            + case when mod(trunc({_RAW} * 100), 2) = 0 then 0 else sign({_RAW}) end) / 100
    else round({_RAW}, 2)
end, 2)"""

# Its parameters are bound by their names in the catalogue, the states by theirs.
RESULTS_QUERY = f"""
with annexes_fetched as ({fetched_sql(ANNEXES.name)}),
linked as (
    select a.*, coalesce(a.old_value_with_vat > 0 and a.new_value_with_vat is not null, false)
        as usable
    from annex a
    where a.contract_id is not null
),
of_contract as (
    select contract_id,
        count(*) as annex_count,
        count(*) filter (where usable) >= 2
            and coalesce(bool_or(usable and published_at is null), false) as order_unknown,
        bool_or(not usable) as any_unusable,
        (array_agg(old_value_with_vat order by {_FIRST}) filter (where usable))[1]
            as value_before,
        (array_agg(new_value_with_vat order by {_LAST}) filter (where usable))[1] as value_now,
        (array_agg(portal_url order by {_LAST}) filter (where usable))[1] as last_portal_url,
        (array_agg(snapshot_id order by {_LAST}) filter (where usable))[1] as last_snapshot_id,
        max(value_increase_percent) filter (where usable) as largest_single_increase_percent,
        jsonb_agg(
            jsonb_build_object(
                'annex_id', id,
                'published_at', published_at,
                'old_value_with_vat', old_value_with_vat,
                'new_value_with_vat', new_value_with_vat,
                'value_increase_percent', value_increase_percent,
                'legal_grounds', legal_grounds,
                'source', {source("portal_url", "snapshot_id")}
            )
            order by {_FIRST}
        ) as annexes
    from linked
    group by contract_id
),
measured as (
    select c.id, c.notice_number, c.tender_id, c.is_framework_agreement, c.value_with_vat,
        c.portal_url, c.snapshot_id,
        coalesce(c.contract_number, '„' || c.subject || '“') as contract_label,
        least(c.signed_on, (c.published_at at time zone 'Europe/Skopje')::date) as first_day,
        coalesce(o.annex_count, 0) as annex_count,
        coalesce(o.order_unknown, false) as order_unknown,
        coalesce(o.any_unusable, false) as any_unusable,
        case when not coalesce(o.order_unknown, false) then o.value_before end as value_before,
        case when not coalesce(o.order_unknown, false) then o.value_now end as value_now,
        o.last_portal_url, o.last_snapshot_id, o.largest_single_increase_percent,
        coalesce(o.annexes, '[]'::jsonb) as annexes
    from contract c
    left join of_contract o on o.contract_id = c.id
),
contract_result as (
    select m.*,
        case
            when m.order_unknown then null
            when m.value_before is null then 0.00
            else {_INCREASE}
        end as increase_percent,
        f.through as annexes_fetched_through,
        coalesce(m.first_day between f.complete_from and f.through, false) as fetched_completely
    from measured m
    cross join annexes_fetched f
),
reasoned as (
    select *,
        case
            when order_unknown then '{ANNEX_ORDER_UNKNOWN}'
            when increase_percent >= cast(:min_increase_percent as numeric) then null
            when first_day is null then '{CONTRACT_DATE_MISSING}'
            when any_unusable then '{ANNEX_VALUE_MISSING}'
            when not fetched_completely then '{ANNEXES_NOT_FETCHED}'
        end as no_data_reason
    from contract_result
)
select
    id::text as subject_key,
    case
        when no_data_reason is not null then :no_data
        when increase_percent >= cast(:min_increase_percent as numeric) then :triggered
        else :not_triggered
    end as state,
    increase_percent as value,
    no_data_reason,
    tender_id,
    null::text as buyer_id,
    null::text as supplier_id,
    jsonb_build_object(
        'contract_id', id::text,
        'contract_label', contract_label,
        'notice_number', notice_number,
        'tender_id', tender_id,
        'is_framework_agreement', is_framework_agreement,
        'contract_value_with_vat', value_with_vat,
        'value_before', value_before,
        'value_now', value_now,
        'increase_percent', increase_percent,
        'largest_single_increase_percent', largest_single_increase_percent,
        'annex_count', annex_count,
        'annexes', annexes,
        'annexes_fetched_through', annexes_fetched_through,
        'source', case
            when value_now is not null then {source("last_portal_url", "last_snapshot_id")}
            else {source("portal_url", "snapshot_id")}
        end
    ) as evidence
from reasoned
"""
