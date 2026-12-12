"""SQL for the written catalogue's "Fetched completely" (docs/indicator-catalogue.md).

A `backfill_window` row of a kind makes each of its days final, from `first_day` to the
earlier of `last_day` and the UTC date of `completed_at` minus 2 days: `_is_final` in
`scraper/backfill.py`, applied day by day. A kind is fetched through `D(kind)`, its
latest final day, and fetched completely from day `a` to day `b` when `a <= b` and every
day from `a` to `b` is final.
"""


def fetched_sql(kind: str) -> str:
    """The SQL of a one-row table about the kind (a name from `scraper/kinds.py`):
    `through`, the day it is fetched through, and `complete_from`, the first day of the run
    of final days that ends on `through`. Both are null when the kind has no final day.

    The kind is fetched completely from `a` to `through` exactly when
    `complete_from <= a <= through`.
    """
    return f"""
select max(day) as through, min(day) filter (where island = last_island) as complete_from
from (
    select day, island, max(island) over () as last_island
    from (
        select day, day - (row_number() over (order by day))::int as island
        from (
            select distinct generate_series(
                w.first_day::timestamp,
                least(w.last_day, (w.completed_at at time zone 'UTC')::date - 2)::timestamp,
                interval '1 day'
            )::date as day
            from backfill_window w
            where w.kind = '{kind}'
        ) final_day
    ) numbered
) island
"""
