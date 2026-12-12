"""Seam 1, the normaliser: Annex records become Annexes, each linked to the Contract it
changes.

Expected values are read off the recorded fixtures by hand (tests/support/annexes.py
names them; tests/fixtures/e_nabavki/annex-cases/cases.json says what each case shows).
An Annex's publication instant is its Information.DeliveryDate, which is the annexes
list's AnnouncementDate for it: notice 20643/2025's Annex, /Date(1796399648590)/, is
16:54 on 4 December 2026 in Skopje, 15:54 UTC.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from tests.support import annexes, contracts
from tests.support.annexes import annexing
from tests.support.contracts import case
from tests.support.databases import rows
from tests.support.records import changed

ANNEX_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-accp-change-contract/"
MEALS = UUID("d286975f-24d3-49a2-bd76-0931c2eb1836")  # 20643/2025: 14 months, value unchanged
STREETS = UUID("2de33e9d-4855-4767-9183-b269c24f6623")  # 16638/2025's second Annex
DAYS = UUID("ad116750-f057-46ed-96ad-c0883c37ada6")  # 15574/2025: 442 days
FURNITURE = UUID("f6da7475-ffaa-4ced-8087-be6ca37cb55e")  # 12 months, 2.11.2026-1.11.2027
UNFORESEEABLE = (  # Legal ground 3, in the law's words
    "доколку промената е потребна поради околности кои договорниот орган не можел да ги"
    " предвиди и суштински не се менува природата на договорот за јавна набавка или"
    " рамковната спогодба"
)


def test_each_recorded_annex_becomes_an_annex_with_its_values_and_increase(
    database: Engine,
) -> None:
    annexes.load(database, *annexes.recorded_annexes())

    assert rows(
        database,
        "select id, notice_number, published_at, old_value_with_vat, new_value_with_vat,"
        " value_increase_percent, portal_url from annex order by notice_number",
    ) == [
        (
            STREETS,
            "16638/2025",
            datetime(2026, 12, 4, 15, 24, 20, 20000, tzinfo=UTC),
            Decimal("16737933.02"),
            Decimal("17634854.62"),
            Decimal("5.36"),  # 896,921.60 more
            f"{ANNEX_PAGE}{STREETS}",
        ),
        (
            MEALS,
            "20643/2025",
            datetime(2026, 12, 4, 15, 54, 8, 590000, tzinfo=UTC),
            Decimal("4305000.00"),
            Decimal("4305000.00"),
            Decimal("0.00"),
            f"{ANNEX_PAGE}{MEALS}",
        ),
    ]


def test_an_annex_has_its_legal_grounds_and_reason(database: Engine) -> None:
    annexes.load(database, annexes.recorded("16638/2025"), annexes.case("duration-in-days"))

    assert rows(
        database,
        "select notice_number, legal_ground_codes, legal_grounds, reason from annex order by 1",
    ) == [
        (
            "15574/2025",
            [1],
            [
                "доколку измените, без оглед на нивната парична вредност, се предвидени во"
                " тендерската документација на јасен, прецизен и недвосмислен начин, како што"
                " се одредби за корекција на цени или опции"
            ],
            "Продолжување ба рок за изведба",  # Sic
        ),
        ("16638/2025", [3], [UNFORESEEABLE], "поради објективни причини"),
    ]


def test_an_annex_is_linked_to_its_contract_once_argos_has_it(database: Engine) -> None:
    """Kept, unlinked, while Argos lacks the Contract; linked by the run that has it."""
    furniture = case("awarded-the-higher-of-two-offers")
    annexes.load(database, annexing(annexes.recorded("16638/2025"), furniture))
    assert rows(database, "select id, notice_number, contract_id from annex") == [
        (STREETS, "16612/2026", None)
    ]

    contracts.load(database, furniture)

    assert rows(database, "select id, contract_id from annex") == [(STREETS, FURNITURE)]


def test_where_both_give_an_end_date_the_duration_change_is_the_days_between_them(
    database: Engine,
) -> None:
    """Of any sign. Pointed at a Contract that ends on 1 November 2027, an Annex that ends
    on 10 March 2027 brings the end 236 days forward."""
    furniture = case("awarded-the-higher-of-two-offers")
    annexes.load(database, furniture, annexing(annexes.case("duration-with-dates"), furniture))

    assert durations(database) == [
        ("16612/2026", True, 15, None, date(2025, 12, 10), date(2027, 3, 10), None, -236)
    ]


def test_without_both_end_dates_the_duration_change_is_in_months(database: Engine) -> None:
    """14 months, for a Contract signed for 12."""
    twelve_months = case("awarded-the-lower-of-two-offers")
    annexes.load(database, twelve_months, annexing(annexes.recorded("20643/2025"), twelve_months))

    assert durations(database) == [("19643/2026", True, 14, None, None, None, 2, None)]


def test_without_both_end_dates_or_months_the_duration_change_is_in_days(
    database: Engine,
) -> None:
    """442 days, for a Contract signed for 12 months or 365 days."""
    [hygiene, _] = contracts.recorded_contracts()
    annexes.load(database, hygiene, annexing(annexes.case("duration-in-days"), hygiene))

    assert durations(database) == [("16185/2026", True, None, 442, None, None, None, 77)]


def test_an_annex_that_gives_fewer_months_than_the_contract_had_gives_no_duration_change(
    database: Engine,
) -> None:
    """It most likely gives only the extension: 1 month (30 days, 20 November to 20
    December 2026), for a Contract signed for 12 months."""
    twelve_months = case("awarded-the-lower-of-two-offers")
    annexes.load(database, twelve_months, annexing(annexes.case("extension-only"), twelve_months))

    assert durations(database) == [
        ("19643/2026", True, 1, 30, date(2026, 11, 20), date(2026, 12, 20), None, None)
    ]


def test_an_annex_that_does_not_change_the_duration_gives_no_duration_change(
    database: Engine,
) -> None:
    """A made-up value-only variant: the dated Annex, saying it doesn't change the duration
    and repeating the Contract's own (12 months, 2 November 2026 to 1 November 2027). That
    is no change of 0 days: there is no change to measure."""
    furniture = case("awarded-the-higher-of-two-offers")

    def change_the_value_alone(record: dict[str, Any]) -> None:
        record["HasAgreementDurationChanges"] = False
        record["OtherDetails"] = furniture.json()["OtherDetails"]

    annex = changed(
        annexing(annexes.case("duration-with-dates"), furniture), change_the_value_alone
    )
    annexes.load(database, furniture, annex)

    assert durations(database) == [
        ("16612/2026", False, 12, 365, date(2026, 11, 2), date(2027, 11, 1), None, None)
    ]


def test_each_annex_of_a_chain_is_measured_against_the_value_before_it(
    database: Engine,
) -> None:
    """Two Annexes to one Contract, the earlier one made up from the Annex of 3 December:
    it raises the value from 15,000,000.00 to 16,737,933.02, the old value of the real one
    of 4 December. Stored newest first, they still come oldest first by publication."""
    furniture = case("awarded-the-higher-of-two-offers")

    def raise_to_where_the_next_one_starts(record: dict[str, Any]) -> None:
        record["Information"]["AcppChangeOldAssignedValue"] = 15000000.00
        record["Information"]["AssignedValue"] = 16737933.02

    first = changed(
        annexing(annexes.case("duration-in-days"), furniture), raise_to_where_the_next_one_starts
    )
    annexes.load(database, furniture, annexing(annexes.recorded("16638/2025"), furniture), first)

    assert rows(
        database,
        "select id, published_at, old_value_with_vat, new_value_with_vat, value_increase_percent"
        " from annex where contract_id = :furniture order by published_at",
        furniture=FURNITURE,
    ) == [
        (
            DAYS,
            datetime(2026, 12, 3, 7, 58, 27, 43000, tzinfo=UTC),
            Decimal("15000000.00"),
            Decimal("16737933.02"),
            Decimal("11.59"),  # 1,737,933.02 of 15,000,000.00
        ),
        (
            STREETS,
            datetime(2026, 12, 4, 15, 24, 20, 20000, tzinfo=UTC),
            Decimal("16737933.02"),
            Decimal("17634854.62"),
            Decimal("5.36"),  # 896,921.60 of 16,737,933.02, not of 15,000,000.00
        ),
    ]


def test_an_annex_without_its_contract_has_no_duration_change(database: Engine) -> None:
    annexes.load(database, annexes.recorded("20643/2025"))

    assert durations(database) == [("20643/2025", True, 14, None, None, None, None, None)]


def test_a_cut_in_value_is_a_negative_increase(database: Engine) -> None:
    def cut_the_value(record: dict[str, Any]) -> None:
        record["Information"]["AssignedValue"] = 15064139.72  # 10% less than 16,737,933.02

    annexes.load(database, changed(annexes.recorded("16638/2025"), cut_the_value))

    assert rows(database, "select new_value_with_vat, value_increase_percent from annex") == [
        (Decimal("15064139.72"), Decimal("-10.00"))
    ]


def durations(engine: Engine) -> list[tuple[Any, ...]]:
    """Each Annex's duration and duration change, by its notice number: its Contract's
    notice number when `annexing` pointed it at a Contract."""
    return rows(
        engine,
        "select notice_number, changes_duration, duration_months, duration_days, starts_on,"
        " ends_on, duration_change_months, duration_change_days from annex order by 1",
    )
