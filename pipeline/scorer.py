"""The scorer: indicator results become Risk Scores of Tenders, Buyers and Suppliers.

It follows the written catalogue's Scoring section (docs/indicator-catalogue.md):

- A result counts for the subject its row names (`tender_id`, `buyer_id`, `supplier_id`),
  where its indicator's catalogue entry says it counts for that kind of subject.
- At a subject, an indicator applies where it has results there, or, if its entry says it
  applies always, at every subject of the kind (every Tender, every Buyer, every Supplier
  that may receive a Risk Score). Its strength is, by its entry: the share of its
  triggered results among those with data, or 1 if any of those is triggered. Its coverage
  is the share of its results there that have data: 0 where it has none.
- A family's score is 100 × the weighted mean of the strengths of its indicators with data
  there, and null ("no data", never 0) when none has data. Its coverage is the weighted
  mean of the coverages of its indicators that apply there.
- The composite is the weighted mean of the family scores that are not null, and null when
  all are. Its coverage is the weighted mean of every family's coverage, a family with no
  row counting 0.

A subject gets a row for each family with an indicator that applies there, and a composite
row. A family without one has no row (which saves space), and the API shows it as "no
data" with coverage 0. No Supplier that may not receive a Risk Score
(`pipeline.catalogue.supplier_may_receive_a_risk_score`) ever gets a row, whatever the
results say. Like the results, only the latest run's scores are kept, replaced in the
caller's transaction. Everything runs in the database.
"""

from collections.abc import Mapping, Sequence

from sqlalchemy import Connection, delete, text

from db.schema import risk_score
from pipeline.catalogue import (
    CATALOGUE_VERSION,
    COMPOSITE,
    FAMILY_WEIGHTS,
    TRIGGERED,
    Indicator,
    supplier_may_receive_a_risk_score,
)


def score(connection: Connection, run_id: int, catalogue: tuple[Indicator, ...]) -> None:
    """Replace every Risk Score with those of this run's results."""
    connection.execute(delete(risk_score))
    rules = [
        {
            "indicator_id": indicator.id,
            "family": indicator.family,
            "weight": indicator.weight,
            "subject_type": rule.subject_type,
            "strength": rule.strength,
            "always": rule.applies == "always",
        }
        for indicator in catalogue
        for rule in indicator.counts_for
    ]
    if not rules:
        return
    families = [{"family": family, "weight": weight} for family, weight in FAMILY_WEIGHTS.items()]
    counts_for, counts_for_binds = _values("counts_for", rules, {"weight": "float8"})
    family_weight, family_weight_binds = _values("family_weight", families, {"weight": "float8"})
    connection.execute(
        text(_scores_query(counts_for, family_weight)),
        {
            **counts_for_binds,
            **family_weight_binds,
            "triggered": TRIGGERED,
            "composite": COMPOSITE,
            "weights_version": CATALOGUE_VERSION,
            "run_id": run_id,
        },
    )


def _values(
    name: str, rows: Sequence[Mapping[str, object]], casts: Mapping[str, str]
) -> tuple[str, dict[str, object]]:
    """A common table expression `name (columns) as (values ...)` of these rows, each value a
    bind parameter named after the table, its row and its column; and those parameters."""
    columns = list(rows[0])
    binds: dict[str, object] = {}
    values = []
    for number, row in enumerate(rows):
        cells = []
        for column in columns:
            bind = f"{name}_{number}_{column}"
            binds[bind] = row[column]
            cells.append(f"cast(:{bind} as {casts[column]})" if column in casts else f":{bind}")
        values.append(f"({', '.join(cells)})")
    return f"{name} ({', '.join(columns)}) as (values {', '.join(values)})", binds


def _scores_query(counts_for: str, family_weight: str) -> str:
    """The query that scores every subject, given the two tables of the catalogue's rules:
    which indicators count for which subjects, and the families' weights."""
    may_receive = supplier_may_receive_a_risk_score("s")
    return f"""
with {counts_for},
{family_weight},
counted as (
    select 'tender' as subject_type, r.tender_id::text as subject_id, r.indicator_id,
        r.has_data, r.state
    from indicator_result r where r.tender_id is not null
    union all
    select 'buyer', r.buyer_id, r.indicator_id, r.has_data, r.state
    from indicator_result r where r.buyer_id is not null
    union all
    select 'supplier', r.supplier_id, r.indicator_id, r.has_data, r.state
    from indicator_result r
    join supplier s on s.id = r.supplier_id
    where {may_receive}
),
with_results as (
    select c.subject_type, c.subject_id, c.indicator_id, k.family, k.weight, k.strength,
        count(*) as results,
        count(*) filter (where c.has_data) as with_data,
        count(*) filter (where c.state = :triggered) as triggered
    from counted c
    join counts_for k on k.indicator_id = c.indicator_id and k.subject_type = c.subject_type
    group by c.subject_type, c.subject_id, c.indicator_id, k.family, k.weight, k.strength
),
every_subject as (
    select 'tender' as subject_type, t.id::text as subject_id from tender t
    union all
    select 'buyer', b.id from buyer b
    union all
    select 'supplier', s.id from supplier s where {may_receive}
),
indicator_at as (
    select subject_type, subject_id, family, weight, strength, results, with_data, triggered
    from with_results
    union all
    select e.subject_type, e.subject_id, k.family, k.weight, k.strength, 0, 0, 0
    from counts_for k
    join every_subject e on e.subject_type = k.subject_type
    where k.always and not exists (
        select from with_results r
        where r.subject_type = e.subject_type and r.subject_id = e.subject_id
            and r.indicator_id = k.indicator_id
    )
),
family_at as (
    select subject_type, subject_id, family,
        100 * sum(weight * case
            when strength = 'share' then triggered::float8 / with_data
            else (triggered > 0)::int::float8
        end) filter (where with_data > 0)
        / sum(weight) filter (where with_data > 0) as score,
        sum(weight * case when results = 0 then 0 else with_data::float8 / results end)
        / sum(weight) as coverage
    from indicator_at
    group by subject_type, subject_id, family
),
composite_at as (
    select f.subject_type, f.subject_id,
        sum(w.weight * f.score) filter (where f.score is not null)
        / sum(w.weight) filter (where f.score is not null) as score,
        sum(w.weight * f.coverage) / (select sum(weight) from family_weight) as coverage
    from family_at f
    join family_weight w on w.family = f.family
    group by f.subject_type, f.subject_id
)
insert into risk_score (subject_type, subject_id, family, score, coverage, weights_version, run_id)
select subject_type, subject_id, family, score, coverage, :weights_version, :run_id
from family_at
union all
select subject_type, subject_id, :composite, score, coverage, :weights_version, :run_id
from composite_at
"""
