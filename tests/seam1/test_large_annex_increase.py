"""Seam 1, the Risk Indicator large_annex_increase: what a pipeline run leaves in
indicator_result.

Run the pipeline on recorded Contract and Annex records, then check the results it stored.
The formula is the written catalogue's (docs/indicator-catalogue.md,
`large_annex_increase`). No recorded Annex changes a recorded Contract, so each test points
Annexes at the sole-trader Contract record (tests/support/annexes.py: `annexing`). That
Contract was signed on 12.08.2026 (in Skopje) and published on 03.12.2026, so the first day
an Annex could exist is 12.08.2026. The Annexes, read off the records by hand:
- duration-with-dates, published 04.12.2026 at 08:08 UTC: 708,000.00 to 849,600.00, +20%;
- the annexes recording's Annex of 16638/2025, published 04.12.2026 at 15:24 UTC:
  16,737,933.02 to 17,634,854.62, +5.36%.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine

from tests.support import annexes, contracts, records
from tests.support.annexes import annexing
from tests.support.backfill_windows import fetched_completely
from tests.support.databases import rows
from tests.support.records import changed

SOLE_TRADER = "9094d5a5-ff79-440b-b9d4-42d8bf25f6b3"  # 13662/2026
TWENTY_PERCENT = "ee742ff4-c766-42a3-a998-9eb80cf4519a"  # duration-with-dates
FIVE_PERCENT = "2de33e9d-4855-4767-9183-b269c24f6623"  # 16638/2025's second Annex
ANNEX_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-accp-change-contract/"
CONTRACT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
# A window holding every day from before the Contract was signed, complete long enough
# after its last day for all of them to be final: annexes fetched through 11.12.2026.
SINCE_JULY = (date(2026, 7, 1), date(2026, 12, 11), datetime(2026, 12, 13, 9, tzinfo=UTC))


def contract() -> Any:
    return contracts.case("sole-trader")


def twenty_percent() -> Any:
    return annexing(annexes.case("duration-with-dates"), contract())


def five_percent() -> Any:
    return annexing(annexes.recorded("16638/2025"), contract())


def with_values(old: str | None, new: str | None) -> Any:
    def change(record: dict[str, Any]) -> None:
        record["Information"]["AcppChangeOldAssignedValue"] = old
        record["Information"]["AssignedValue"] = new

    return change


def result(engine: Engine) -> tuple[Any, ...]:
    [found] = rows(
        engine,
        "select subject_key, state, value, no_data_reason, has_data from indicator_result"
        " where indicator_id = 'large_annex_increase'",
    )
    return found


def evidence(engine: Engine) -> dict[str, Any]:
    [(found,)] = rows(
        engine,
        "select evidence from indicator_result where indicator_id = 'large_annex_increase'",
    )
    assert isinstance(found, dict)
    return found


def load(engine: Engine, *exchanges: Any, windows: tuple[Any, ...] = ()) -> None:
    for first_day, last_day, completed_at in windows:
        fetched_completely(engine, "annexes", first_day, last_day, completed_at)
    records.load(engine, [contract(), *exchanges])


def test_chained_annexes_that_add_up_to_20_percent_or_more_are_triggered(
    database: Engine,
) -> None:
    # The first Annex now goes from 14,000,000.00 to 16,737,933.02 (+19.56%), the second
    # on from there to 17,634,854.62 (+5.36%). Neither reaches 20%, together +25.96%.
    first = changed(twenty_percent(), with_values("14000000.00", "16737933.02"))
    load(database, first, five_percent())

    assert result(database) == (SOLE_TRADER, "triggered", Decimal("25.96"), None, True)
    found = evidence(database)
    assert (
        found["value_before"],
        found["value_now"],
        found["increase_percent"],
        found["largest_single_increase_percent"],
        found["annex_count"],
    ) == (14000000.00, 17634854.62, 25.96, 19.56, 2)
    assert [annex["annex_id"] for annex in found["annexes"]] == [TWENTY_PERCENT, FIVE_PERCENT]
    assert found["source"]["portal_url"] == f"{ANNEX_PAGE}{FIVE_PERCENT}"


def test_an_increase_of_exactly_20_percent_is_triggered(database: Engine) -> None:
    load(database, twenty_percent())

    assert result(database) == (SOLE_TRADER, "triggered", Decimal("20.00"), None, True)


def test_an_annex_below_the_cut_off_is_not_triggered_once_annexes_are_fetched_completely(
    database: Engine,
) -> None:
    load(database, five_percent(), windows=(SINCE_JULY,))

    assert result(database) == (SOLE_TRADER, "not_triggered", Decimal("5.36"), None, True)


def test_an_annex_below_the_cut_off_has_no_data_while_annexes_are_not_fetched(
    database: Engine,
) -> None:
    load(database, five_percent())

    assert result(database) == (
        SOLE_TRADER,
        "no_data",
        Decimal("5.36"),
        "annexes_not_fetched",
        False,
    )


@pytest.mark.parametrize(
    ("windows", "expected"),
    [
        pytest.param((SINCE_JULY,), ("not_triggered", None), id="fetched-completely"),
        pytest.param((), ("no_data", "annexes_not_fetched"), id="no-window"),
        pytest.param(
            # Complete on 13.08.2026: final only through 11.08.2026, before it was signed.
            ((date(2026, 7, 1), date(2026, 12, 11), datetime(2026, 8, 13, 9, tzinfo=UTC)),),
            ("no_data", "annexes_not_fetched"),
            id="final-only-before-it-was-signed",
        ),
        pytest.param(
            # The first window was complete on 16.08.2026 (UTC) and so is final only
            # through 14.08.2026: 15.08.2026 is a gap.
            (
                (date(2026, 7, 1), date(2026, 8, 15), datetime(2026, 8, 16, 23, 30, tzinfo=UTC)),
                (date(2026, 8, 16), date(2026, 12, 11), datetime(2026, 12, 13, 9, tzinfo=UTC)),
            ),
            ("no_data", "annexes_not_fetched"),
            id="a-day-not-final-yet",
        ),
        pytest.param(
            # The same windows, the first complete a day later: every day is final.
            (
                (date(2026, 7, 1), date(2026, 8, 15), datetime(2026, 8, 17, 6, tzinfo=UTC)),
                (date(2026, 8, 16), date(2026, 12, 11), datetime(2026, 12, 13, 9, tzinfo=UTC)),
            ),
            ("not_triggered", None),
            id="every-day-final",
        ),
    ],
)
def test_a_contract_without_an_annex_is_not_triggered_only_when_annexes_are_fetched_completely(
    database: Engine, windows: tuple[Any, ...], expected: tuple[str, str | None]
) -> None:
    load(database, windows=windows)

    state, no_data_reason = expected
    assert result(database) == (
        SOLE_TRADER,
        state,
        Decimal("0.00"),
        no_data_reason,
        no_data_reason is None,
    )
    found = evidence(database)
    assert (found["annex_count"], found["annexes"], found["value_before"]) == (0, [], None)
    assert found["source"]["portal_url"] == f"{CONTRACT_PAGE}{SOLE_TRADER}"


def test_annexes_are_fetched_through_their_latest_final_day(database: Engine) -> None:
    # Complete on 12.12.2026 at 08:00 UTC: final through 10.12.2026, not 11.12.2026.
    window = (date(2026, 7, 1), date(2026, 12, 11), datetime(2026, 12, 12, 8, tzinfo=UTC))
    load(database, windows=(window,))

    assert result(database)[1] == "not_triggered"
    assert evidence(database)["annexes_fetched_through"] == "2026-12-10"


@pytest.mark.parametrize(("old", "new"), [(None, "849600.00"), ("0", "849600.00"), ("1", None)])
@pytest.mark.parametrize(
    "windows", [(SINCE_JULY,), ()], ids=["annexes-fetched", "annexes-not-fetched"]
)
def test_an_annex_without_a_usable_value_gives_no_data(
    database: Engine, old: str | None, new: str | None, windows: tuple[Any, ...]
) -> None:
    # Checked before whether Annexes are fetched completely (the No data table's order).
    unusable = changed(twenty_percent(), with_values(old, new))
    load(database, unusable, five_percent(), windows=windows)

    assert result(database) == (
        SOLE_TRADER,
        "no_data",
        Decimal("5.36"),
        "annex_value_missing",
        False,
    )


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        pytest.param("1200.05", "20.00", id="20.005-to-even-down"),
        pytest.param("1200.15", "20.02", id="20.015-to-even-up"),
        pytest.param("1200.25", "20.02", id="20.025-to-even-down"),
    ],
)
def test_the_increase_is_rounded_half_to_even_as_an_annexs_own_figure_is(
    database: Engine, new: str, expected: str
) -> None:
    # From 1,000.00: an increase of exactly 20.005%, 20.015% or 20.025%.
    load(database, changed(twenty_percent(), with_values("1000.00", new)))

    assert result(database)[2] == Decimal(expected)
    assert rows(database, "select value_increase_percent from annex") == [(Decimal(expected),)]


def test_an_increase_the_usable_annexes_show_is_triggered_beside_an_unusable_annex(
    database: Engine,
) -> None:
    unusable = changed(five_percent(), with_values(None, None))
    load(database, twenty_percent(), unusable)

    assert result(database) == (SOLE_TRADER, "triggered", Decimal("20.00"), None, True)
    assert evidence(database)["annex_count"] == 2


def test_two_annexes_one_without_a_publication_date_give_no_data(database: Engine) -> None:
    def undated(record: dict[str, Any]) -> None:
        record["Information"]["DeliveryDate"] = None

    load(database, changed(twenty_percent(), undated), five_percent(), windows=(SINCE_JULY,))

    assert result(database) == (SOLE_TRADER, "no_data", None, "annex_order_unknown", False)


def test_a_contract_without_a_signing_or_publication_date_gives_no_data(
    database: Engine,
) -> None:
    def undated(record: dict[str, Any]) -> None:
        record["AnnouncementDate"] = None
        record["Information"]["AssignementDate"] = None

    fetched_completely(database, "annexes", *SINCE_JULY)
    records.load(database, [changed(contract(), undated)])

    assert result(database) == (
        SOLE_TRADER,
        "no_data",
        Decimal("0.00"),
        "contract_date_missing",
        False,
    )


def test_the_evidence_lists_each_annex_without_the_buyers_reason(database: Engine) -> None:
    load(database, twenty_percent(), windows=(SINCE_JULY,))

    found = evidence(database)
    [(snapshot_id, legal_grounds)] = rows(
        database, "select snapshot_id, legal_grounds from annex where id = :id", id=TWENTY_PERCENT
    )
    [(contract_number,)] = rows(
        database, "select contract_number from contract where id = :id", id=SOLE_TRADER
    )
    annex = {
        "annex_id": TWENTY_PERCENT,
        "old_value_with_vat": 708000.00,
        "new_value_with_vat": 849600.00,
        "value_increase_percent": 20.00,
        "legal_grounds": legal_grounds,
        "source": {"portal_url": f"{ANNEX_PAGE}{TWENTY_PERCENT}", "snapshot_id": snapshot_id},
    }
    [listed] = found.pop("annexes")
    published_at = datetime.fromisoformat(listed.pop("published_at"))
    assert published_at == datetime(2026, 12, 4, 8, 8, 46, 343000, tzinfo=UTC)
    assert listed == annex
    assert found == {
        "contract_id": SOLE_TRADER,
        "contract_label": contract_number,
        "notice_number": "13662/2026",
        "tender_id": None,
        "is_framework_agreement": False,
        "contract_value_with_vat": 236000.00,
        "value_before": 708000.00,
        "value_now": 849600.00,
        "increase_percent": 20.00,
        "largest_single_increase_percent": 20.00,
        "annex_count": 1,
        "annexes_fetched_through": "2026-12-11",
        "source": annex["source"],
    }
