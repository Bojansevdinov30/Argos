"""Seam 1, the normaliser: realized-Contract records become reports of how far each
Contract was realized and paid, linked to the Contract they report on.

Expected values are read off the recorded fixtures by hand (tests/support/
realized_contracts.py names them; tests/fixtures/e_nabavki/realized-contract-cases/
cases.json says what each case shows). Two cases report on Contracts the contract cases
hold: real pairs, whose Contract records link to their reports.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from tests.support import contracts, realized_contracts
from tests.support.contracts import case
from tests.support.databases import rows
from tests.support.realized_contracts import before_its_report, linking, realizing
from tests.support.records import changed

REPORT_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-realized-contract/"
# The reports, by their portal ids: the ids the requests for them and their pages name.
IN_PART = UUID("805a6b25-cfa5-44ab-bd22-e88069519359")  # 18487/2026, Lots 8, 14, 18, 19, 22-25
IN_FULL = UUID("badc49a1-8a3f-4695-8d1e-b5574f2d4291")  # 18741/2026, undivided
NOT_REALIZED = UUID("3c67a894-ff08-4d08-9579-6e0f216541bf")  # 19064/2025, Lot 111
SOFTWARE = UUID("2a79032e-500c-45dc-9e98-3f24c6bf848c")  # 16099/2025, recorded
SOFTWARE_TOO = UUID("8281b9fb-cfb3-42f6-a741-31e6886194d3")  # 15890/2025, recorded
# The Contracts, by their records' ids.
CHEMICALS = UUID("fe185fa9-2bce-4137-a6d3-86c8e211af8d")  # Its record links to IN_PART
OTHER_LOTS = UUID("86600f00-fd11-4904-a634-f6dc0497fe64")  # 18487/2026, Lots 26 and 27
WINTER_SERVICE = UUID("ad82ff5d-6cc1-421f-9c61-07679c42eafe")  # Its record links to IN_FULL
FURNITURE = UUID("f6da7475-ffaa-4ced-8087-be6ca37cb55e")  # 16612/2026, links to no report
INTER_HEM = (
    "Трговско друштво за вработување на инвалидни лица ИНТЕР-ХЕМ ДООЕЛ Друштво за"
    " производство,промет и услуги во хемиската индустрија-Скопје"
)
BI_EL = "Друштво за трговија,производство и услуги БИ-ЕЛ ИНЖИНЕРИНГ увоз-извоз ДООЕЛ Струмица"
LINK = "contract_record"
MATCH = "notice_lots_supplier"


def test_each_report_is_kept_with_its_realized_and_paid_amounts(database: Engine) -> None:
    realized_contracts.load(database)

    assert rows(
        database,
        "select id, notice_number, supplier_name, lot_numbers, contract_value_with_vat,"
        " realized_value_with_vat, paid_value_with_vat, extent, published_at"
        " from realized_contract where id in (:in_part, :not_realized, :software) order by 2",
        in_part=IN_PART,
        not_realized=NOT_REALIZED,
        software=SOFTWARE,
    ) == [
        (
            SOFTWARE,
            "16099/2025",
            "Друштво за производство, трговија и услуги ЈОНГИС увоз-извоз ДООЕЛ Охрид",
            [],  # Undivided
            Decimal("1598664.00"),
            Decimal("1598664.00"),
            Decimal("1598664.00"),
            "full",
            datetime(2026, 12, 7, 15, 5, 56, 297000, tzinfo=UTC),
        ),
        (
            IN_PART,
            "18487/2026",
            INTER_HEM,
            [8, 14, 18, 19, 22, 23, 24, 25],
            Decimal("84193.00"),
            Decimal("23391.00"),
            Decimal("3621.00"),  # Less paid than realized
            "partial",
            datetime(2026, 12, 7, 7, 20, 45, 997000, tzinfo=UTC),
        ),
        (
            NOT_REALIZED,
            "19064/2025",
            BI_EL,
            [111],
            Decimal("28320.00"),
            Decimal("0.00"),
            Decimal("0.00"),
            "not_realized",
            datetime(2026, 12, 7, 11, 16, 34, 833000, tzinfo=UTC),
        ),
    ]
    assert rows(database, "select count(*) from realized_contract") == [(5,)]


def test_a_report_is_kept_under_the_portal_id_its_page_has(database: Engine) -> None:
    """Not under its record's own Id (d85b3ec6 for IN_PART), which no page or link uses."""
    realized_contracts.load(database, realized_contracts.case("realized-in-part"))

    assert rows(database, "select id, portal_url from realized_contract") == [
        (IN_PART, f"{REPORT_PAGE}{IN_PART}")
    ]


def test_a_report_is_linked_to_the_contract_whose_record_links_to_it(database: Engine) -> None:
    """The two real pairs. The report of notice 19064/2025 names the Supplier BI-EL, but no
    Contract record links to it and Argos has no Contract of its notice."""
    contracts.load(
        database,
        case("realized-in-part"),
        case("same-notice-other-lots"),
        case("realized-in-full"),
    )
    realized_contracts.load(database)

    assert links(database) == {
        IN_PART: (CHEMICALS, LINK),
        IN_FULL: (WINTER_SERVICE, LINK),
        NOT_REALIZED: (None, None),
        SOFTWARE: (None, None),
        SOFTWARE_TOO: (None, None),
    }


def test_a_report_no_contract_record_links_to_is_matched_by_notice_lots_and_supplier(
    database: Engine,
) -> None:
    """The real pairs, with the Contract records as fetched before their reports were
    published: the match finds the very Contracts whose records link to the reports."""
    contracts.load(
        database,
        before_its_report(case("realized-in-part")),
        case("same-notice-other-lots"),
        before_its_report(case("realized-in-full")),
    )
    realized_contracts.load(database)

    assert links(database) == {
        IN_PART: (CHEMICALS, MATCH),
        IN_FULL: (WINTER_SERVICE, MATCH),  # Undivided: no Lots to match
        NOT_REALIZED: (None, None),
        SOFTWARE: (None, None),
        SOFTWARE_TOO: (None, None),
    }


def test_the_contract_records_link_wins_over_the_match(database: Engine) -> None:
    """The match would find CHEMICALS, by its Lots and its Supplier; a made-up link from the
    record of the notice's other Contract says otherwise, and the link is followed."""
    report = realized_contracts.case("realized-in-part")
    contracts.load(
        database,
        before_its_report(case("realized-in-part")),
        linking(case("same-notice-other-lots"), report),
    )
    realized_contracts.load(database, report)

    assert links(database) == {IN_PART: (OTHER_LOTS, LINK)}


def test_a_report_two_contract_records_link_to_is_not_linked(database: Engine) -> None:
    """Never seen in the data, and never a guess."""
    report = realized_contracts.case("realized-in-part")
    contracts.load(
        database, case("realized-in-part"), linking(case("same-notice-other-lots"), report)
    )
    realized_contracts.load(database, report)

    assert links(database) == {IN_PART: (None, None)}


def test_a_report_that_comes_before_its_contract_is_linked_once_argos_has_it(
    database: Engine,
) -> None:
    realized_contracts.load(database, realized_contracts.case("realized-in-part"))
    assert links(database) == {IN_PART: (None, None)}

    contracts.load(database, case("realized-in-part"))

    assert links(database) == {IN_PART: (CHEMICALS, LINK)}


def test_a_matched_report_follows_the_link_once_the_contract_record_has_it(
    database: Engine,
) -> None:
    contracts.load(database, before_its_report(case("realized-in-part")))
    realized_contracts.load(database, realized_contracts.case("realized-in-part"))
    assert links(database) == {IN_PART: (CHEMICALS, MATCH)}

    contracts.load(database, case("realized-in-part"))  # Fetched again, after the report

    assert links(database) == {IN_PART: (CHEMICALS, LINK)}


def test_a_report_whose_lots_are_no_contracts_is_not_matched(database: Engine) -> None:
    def report_on_lot_8_alone(record: dict[str, Any]) -> None:
        record["Lots"] = record["Lots"][:1]

    contracts.load(
        database, before_its_report(case("realized-in-part")), case("same-notice-other-lots")
    )
    realized_contracts.load(
        database, changed(realized_contracts.case("realized-in-part"), report_on_lot_8_alone)
    )

    assert links(database) == {IN_PART: (None, None)}


def test_a_report_naming_another_supplier_is_not_matched(database: Engine) -> None:
    """Even where its notice number and Lots point at one Contract: never a guess."""

    def name_another_supplier(record: dict[str, Any]) -> None:
        record["VendorName"] = BI_EL

    contracts.load(
        database, before_its_report(case("realized-in-part")), case("same-notice-other-lots")
    )
    realized_contracts.load(
        database, changed(realized_contracts.case("realized-in-part"), name_another_supplier)
    )

    assert links(database) == {IN_PART: (None, None)}


def test_the_suppliers_name_matches_however_it_is_written(database: Engine) -> None:
    def write_the_name_otherwise(record: dict[str, Any]) -> None:
        record["VendorName"] = "  " + INTER_HEM.upper().replace(",", ", ") + "."

    contracts.load(database, before_its_report(case("realized-in-part")))
    realized_contracts.load(
        database, changed(realized_contracts.case("realized-in-part"), write_the_name_otherwise)
    )

    assert links(database) == {IN_PART: (CHEMICALS, MATCH)}


def test_where_two_contracts_cover_the_reports_lots_the_suppliers_name_tells_them_apart(
    database: Engine,
) -> None:
    """A made-up second Contract of notice 18487/2026 for the same Lots, with another
    Supplier, as a framework agreement with several Suppliers would have."""
    lots_of_the_report = case("realized-in-part").json()["Lots"]

    def cover_the_same_lots(record: dict[str, Any]) -> None:
        record["Lots"] = lots_of_the_report

    contracts.load(
        database,
        before_its_report(case("realized-in-part")),
        changed(case("same-notice-other-lots"), cover_the_same_lots),
    )
    realized_contracts.load(database, realized_contracts.case("realized-in-part"))

    assert links(database) == {IN_PART: (CHEMICALS, MATCH)}


def test_a_relabelled_report_is_matched_to_the_contract_it_was_pointed_at(
    database: Engine,
) -> None:
    """The test helper's stand-in pair, as the Tender page tests use it."""
    furniture = case("awarded-the-higher-of-two-offers")
    contracts.load(database, furniture)
    realized_contracts.load(
        database, realizing(realized_contracts.case("realized-in-part"), furniture)
    )

    assert links(database) == {IN_PART: (FURNITURE, MATCH)}


def links(engine: Engine) -> dict[UUID, tuple[UUID | None, str | None]]:
    """Each report's Contract, and how it was linked to it."""
    return {
        report_id: (contract_id, linked_by)
        for report_id, contract_id, linked_by in rows(
            engine, "select id, contract_id, linked_by from realized_contract"
        )
    }
