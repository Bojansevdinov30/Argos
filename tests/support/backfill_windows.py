"""Windows fetched completely, as a backfill records them in `backfill_window`.

The backfill writes one row per window of one record kind once its list pages and detail
records are all in the snapshot log, with the moment that happened (`completed_at`).
Coverage rules read these rows (docs/indicator-catalogue.md, "Fetched completely"): a
window's days are final only up to the UTC date of `completed_at` minus 2 days.
"""

from datetime import UTC, date, datetime

from sqlalchemy import Engine, insert

from db.schema import backfill_window

# A window's first day, last day and the moment it was complete.
Window = tuple[date, date, datetime]

# The 24 months and more to 11.12.2026, all final: repeated_single_bidder's window, from
# 12.12.2024 to 11.12.2026, is fetched completely.
TWO_YEARS: Window = (date(2024, 1, 1), date(2026, 12, 11), datetime(2026, 12, 13, 9, tzinfo=UTC))
# Only the six weeks to 11.12.2026: fetched through 11.12.2026, but not completely over a
# 24-month window.
SIX_WEEKS: Window = (date(2026, 11, 1), date(2026, 12, 11), datetime(2026, 12, 13, 9, tzinfo=UTC))


def fetched_completely(
    engine: Engine,
    kind: str,
    first_day: date,
    last_day: date,
    completed_at: datetime,
    records: int = 0,
) -> None:
    """Record a window of the kind (a name from scraper/kinds.py) as fetched completely."""
    with engine.begin() as connection:
        connection.execute(
            insert(backfill_window).values(
                kind=kind,
                first_day=first_day,
                last_day=last_day,
                records=records,
                completed_at=completed_at,
            )
        )
