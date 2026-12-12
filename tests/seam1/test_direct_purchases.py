"""Seam 1, the normaliser: the rows of the Direct Purchases list become Direct Purchases and
Contracts concluded under framework agreements, each linked to its Buyer and, where the row
gives its ЕМБС, to its Supplier.

Expected values are read off the recorded fixtures by hand (tests/support/direct_purchases.py
names them; tests/fixtures/e_nabavki/direct-purchase-cases/cases.json says what each case
shows). The rows' dates are in Skopje time without an offset: "2026-12-07T13:56:44.267" is
12:56 UTC.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine

from scraper.kinds import CONTRACTS
from tests.support import contracts, direct_purchases
from tests.support.databases import core_rows_as_json, rows
from tests.support.portal import FIXTURES, load_recorded_notices, load_recording
from tests.support.records import changed

COFFEE = UUID("f7e43b13-f2c4-4bd4-9063-a226f80264b2")  # The recording's Direct Purchase
# The recording's Contract concluded under a framework agreement, and that agreement's record
UNDER_AN_AGREEMENT = UUID("f8165724-fb2a-4929-b9d7-efb5b4ef5a31")
FRAMEWORK_AGREEMENT = UUID("1c5cbfd2-d9a5-48e1-afa7-1dc2237058ad")
PARACELSUS = "6473415"  # The Supplier of that agreement, and of the Contract under it
# The Buyer of contract-cases/unit-prices, and of the first four Direct Purchase cases
DENTAL_CLINIC = (
    "Јавна здравствена установа Универзитетски стоматолошки клинички центар Св. Пантелејмон Скопје"
)
PUBLIC_INTEREST = (
    "Правни лица основани за задоволување на потребите од јавен интерес – Член 9 став 1"
    " алинеја б) од Законот"
)
HOSPITAL = "ЈЗУ Градска општа болница „8-ми Септември“ Скопје"  # Of notice 21617/2026
MAKPETROL = "4057643"  # The Supplier of contract-cases/awarded-the-lower-of-two-offers
FARMA_TREJD = "5389917"  # A Bidder in contract-cases/realized-in-part


def test_a_recorded_direct_purchase_has_its_buyer_supplier_subject_date_and_value(
    database: Engine,
) -> None:
    direct_purchases.load(database, direct_purchases.recorded_page())

    assert rows(
        database,
        "select d.id, b.name, s.id, s.name, d.subject, d.contract_type, d.service_category,"
        " d.purchased_on, d.published_at, d.value_with_vat"
        " from direct_purchase d join buyer b on b.id = d.buyer_id"
        " join supplier s on s.id = d.supplier_id",
    ) == [
        (
            COFFEE,
            "Министерство за спорт",
            "7154062",
            "Друштво за трговија и услуги Грин Кафе Дооел Скопје",
            "Договор за набавка на кафе",
            "Goods",
            None,
            date(2026, 12, 7),
            datetime(2026, 12, 7, 12, 56, 44, 267000, tzinfo=UTC),
            Decimal("60000.00"),
        )
    ]


def test_direct_purchases_are_never_stored_as_tenders(database: Engine) -> None:
    """Every recorded row becomes a Direct Purchase or a Contract concluded under a framework
    agreement, and nothing else: no Tender, Lot, Contract, Award, Bidder or Offer."""
    direct_purchases.load(database)

    assert rows(
        database,
        "select (select count(*) from direct_purchase), (select count(*) from call_off)",
    ) == [(1 + len(direct_purchases.PURCHASE_CASES), 1 + len(direct_purchases.CALL_OFF_CASES))]
    assert rows(
        database,
        "select (select count(*) from tender), (select count(*) from lot),"
        " (select count(*) from contract), (select count(*) from award),"
        " (select count(*) from bidder), (select count(*) from offer)",
    ) == [(0, 0, 0, 0, 0, 0)]


def test_a_contract_under_a_framework_agreement_is_kept_apart_linked_to_the_agreement(
    database: Engine,
) -> None:
    """The recording's second row, a Contract concluded under the framework agreement of
    notice 14171/2026: the portal links it to the agreement's Contract record, which is read
    as that Contract. The row is neither a Direct Purchase nor a Tender."""
    direct_purchases.load(
        database,
        direct_purchases.recorded_page(),
        direct_purchases.recorded_framework_agreement(),
    )

    assert rows(database, "select id from direct_purchase") == [(COFFEE,)]
    assert rows(database, "select id, notice_number, is_framework_agreement from contract") == [
        (FRAMEWORK_AGREEMENT, "14171/2026", True)
    ]
    assert rows(
        database,
        "select o.id, o.framework_agreement_id, o.notice_number, b.name, o.supplier_id,"
        " o.subject, o.contract_type, o.signed_on, o.published_at, o.value_with_vat"
        " from call_off o join buyer b on b.id = o.buyer_id",
    ) == [
        (
            UNDER_AN_AGREEMENT,
            FRAMEWORK_AGREEMENT,
            "14171/2026",
            HOSPITAL,
            PARACELSUS,
            "1 Клешта за коагулација",
            "Goods",
            date(2026, 11, 24),
            datetime(2026, 12, 7, 12, 42, 32, 53000, tzinfo=UTC),
            Decimal("500910.00"),
        )
    ]
    assert rows(
        database,
        "select exists (select from contract c"
        " where c.buyer_id = o.buyer_id and c.supplier_id = o.supplier_id),"
        " (select count(*) from tender)"
        " from call_off o",
    ) == [(True, 0)], "the agreement and the Contract under it name one Buyer and one Supplier"


def test_a_contract_under_a_framework_agreement_is_linked_once_argos_has_the_agreement(
    database: Engine,
) -> None:
    direct_purchases.load(database, direct_purchases.recorded_page())

    assert rows(database, "select id, framework_agreement_id, notice_number from call_off") == [
        (UNDER_AN_AGREEMENT, None, "14171/2026")
    ]

    direct_purchases.load(database, direct_purchases.recorded_framework_agreement())

    assert rows(database, "select framework_agreement_id from call_off") == [(FRAMEWORK_AGREEMENT,)]


def test_a_row_is_linked_to_no_contract_but_a_framework_agreement(database: Engine) -> None:
    """The portal links each such row to its framework agreement's record: a Contract that
    is no framework agreement is not taken for one."""
    contracts.load(database, contracts.case("unit-prices"))
    [(contract_id,)] = rows(database, "select id from contract")
    pointing_at_it = {**direct_purchases.recorded_rows()[1], "EntityId": str(contract_id)}

    direct_purchases.load(database, direct_purchases.page([pointing_at_it]))

    assert rows(database, "select framework_agreement_id from call_off") == [(None,)]


def test_a_contract_under_a_framework_agreement_shares_buyers_and_suppliers_with_contracts(
    database: Engine,
) -> None:
    """Општина Аеродром is the Buyer of a Contract (a framework agreement) and of a Contract
    concluded under another agreement; МАКПЕТРОЛ is the Supplier of a Contract and of a
    Contract concluded under a framework agreement by Општина Конче."""
    contracts.load(
        database,
        contracts.case("framework-agreement"),
        contracts.case("awarded-the-lower-of-two-offers"),
    )
    direct_purchases.load(
        database,
        *direct_purchases.case_pages(
            "call-off-by-the-buyer-of-a-contract", "call-off-from-the-supplier-of-a-contract"
        ),
    )

    assert rows(
        database,
        "select o.notice_number, o.framework_agreement_id,"
        " exists (select from contract c where c.buyer_id = o.buyer_id),"
        " exists (select from contract c where c.supplier_id = o.supplier_id)"
        " from call_off o order by o.notice_number",
    ) == [("08817/2026", None, True, False), ("17450/2026", None, False, True)]
    assert rows(database, "select count(*) from supplier where id = :id", id=MAKPETROL) == [(1,)]


def test_the_buyer_and_supplier_only_a_contract_under_an_agreement_names_are_kept(
    database: Engine,
) -> None:
    direct_purchases.load(database, *direct_purchases.case_pages("call-off-without-its-agreement"))

    assert rows(
        database,
        "select b.name, b.address, s.id, s.first_seen from call_off o"
        " join buyer b on b.id = o.buyer_id join supplier s on s.id = o.supplier_id",
    ) == [(HOSPITAL, None, "5283965", date(2026, 12, 1))]


def test_without_an_embs_a_contract_under_an_agreement_has_no_supplier_and_no_name_kept(
    database: Engine,
) -> None:
    without = {
        **direct_purchases.recorded_rows()[1],
        "VendorMB": None,
        "VendorName": "Тест Физичколице",
        "PersonInCharge": "Тест Физичколице",
    }

    direct_purchases.load(database, direct_purchases.page([without]))

    assert rows(database, "select supplier_id, value_with_vat from call_off") == [
        (None, Decimal("500910.00"))
    ]
    assert rows(database, "select count(*) from supplier") == [(0,)]
    assert "Физичколице" not in core_rows_as_json(database)


def test_a_page_of_the_contracts_list_at_the_same_url_gives_no_direct_purchases(
    database: Engine,
) -> None:
    """The Contracts list and the Direct Purchases list share their URL: the request says
    which list a page is of. Rows of the Direct Purchases list under a request for the
    Contracts list are not read as Direct Purchases."""
    (contracts_page,) = [
        e for e in load_recording(FIXTURES / "contracts").exchanges if e.url == CONTRACTS.list_url
    ]
    coffee = direct_purchases.recorded_rows()[0]

    direct_purchases.load(
        database, contracts_page, direct_purchases.page([coffee], contracts_page.request_body)
    )

    assert rows(database, "select count(*) from direct_purchase") == [(0,)]


def test_a_direct_purchase_is_linked_to_the_buyer_a_contract_names_by_the_same_name(
    database: Engine,
) -> None:
    """The clinic's Direct Purchases name it as its Contract record does: they are its
    Direct Purchases, and it keeps the address, city and category the record gives."""
    contracts.load(database, contracts.case("unit-prices"))
    direct_purchases.load(database, *direct_purchases.case_pages("buyer-of-a-contract", "services"))

    assert rows(
        database,
        "select b.name, b.address, b.city, b.category, count(*)"
        " from direct_purchase d join buyer b on b.id = d.buyer_id"
        " where exists (select from contract c where c.buyer_id = b.id)"
        " group by b.id",
    ) == [(DENTAL_CLINIC, "Ул. Majka Tereзa 17", "Скопје", PUBLIC_INTEREST, 2)]
    assert rows(database, "select count(*) from buyer") == [(1,)]


def test_a_direct_purchase_is_linked_to_the_buyer_a_notice_names_by_the_same_name(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    bought_by_the_hospital = {
        **direct_purchases.case("services"),
        "ContractingInstitutionName": HOSPITAL,
    }

    direct_purchases.load(database, direct_purchases.page([bought_by_the_hospital]))

    assert rows(
        database,
        "select count(*) from direct_purchase d"
        " where d.buyer_id in (select buyer_id from tender where notice_number = '21617/2026')",
    ) == [(1,)]


def test_a_buyer_no_tender_or_contract_names_is_known_by_its_name_until_one_does(
    database: Engine,
) -> None:
    direct_purchases.load(database, *direct_purchases.case_pages("buyer-of-a-contract", "services"))

    assert rows(database, "select name, address, city, category from buyer") == [
        (DENTAL_CLINIC, None, None, None)
    ]

    contracts.load(database, contracts.case("unit-prices"))

    assert rows(
        database,
        "select b.address, count(*) from direct_purchase d join buyer b on b.id = d.buyer_id"
        " group by b.address",
    ) == [("Ул. Majka Tereзa 17", 2)]
    assert rows(database, "select count(*) from buyer") == [(1,)]


def test_of_two_buyers_with_the_same_name_neither_is_guessed(database: Engine) -> None:
    def at(address: str) -> Callable[[dict[str, Any]], None]:
        def move(record: dict[str, Any]) -> None:
            record["ContactDetails"].update(
                ContractingInstitutionName=DENTAL_CLINIC, ContractingInstitutionAddress=address
            )

        return move

    contracts.load(
        database,
        changed(contracts.case("unit-prices"), at("Ул. Мајка Тереза 17")),
        changed(contracts.case("awarded-the-higher-of-two-offers"), at("Ул. Водњанска 17")),
    )
    direct_purchases.load(database, *direct_purchases.case_pages("buyer-of-a-contract"))

    assert rows(
        database,
        "select b.name, b.address, exists (select from contract c where c.buyer_id = b.id)"
        " from direct_purchase d join buyer b on b.id = d.buyer_id",
    ) == [(DENTAL_CLINIC, None, False)]


def test_a_supplier_of_direct_purchases_and_of_contracts_is_one_supplier(
    database: Engine,
) -> None:
    """МАКПЕТРОЛ (ЕМБС 4057643) is the Supplier of a Contract and of a Direct Purchase; ФАРМА
    ТРЕЈД (5389917) a Bidder in a Contract and the Supplier of a Direct Purchase."""
    contracts.load(
        database,
        contracts.case("awarded-the-lower-of-two-offers"),
        contracts.case("realized-in-part"),
    )
    direct_purchases.load(
        database, *direct_purchases.case_pages("supplier-of-a-contract", "buyer-of-a-contract")
    )

    assert rows(
        database,
        "select s.id, s.edb, s.city, count(*) from direct_purchase d"
        " join supplier s on s.id = d.supplier_id group by s.id order by s.id",
    ) == [
        (MAKPETROL, "4030954258093", "СКОПЈЕ - ЦЕНТАР", 1),
        (FARMA_TREJD, "4030000407942", "СКОПЈЕ - КИСЕЛА ВОДА", 1),
    ]
    assert rows(
        database,
        "select count(*) from supplier where id in (:makpetrol, :farma_trejd)",
        makpetrol=MAKPETROL,
        farma_trejd=FARMA_TREJD,
    ) == [(2,)]


def test_a_direct_purchase_spells_its_supplier_as_one_more_alias_and_adds_no_empty_facts(
    database: Engine,
) -> None:
    """Published after the Contract record, the Direct Purchase's spelling is the Supplier's
    name; the record's ЕДБ, address and city stay, as the row gives none."""
    contracts.load(database, contracts.case("awarded-the-lower-of-two-offers"))
    later = {
        **direct_purchases.case("supplier-of-a-contract"),
        "VendorName": "МАКПЕТРОЛ АД Скопје",
        "DatePublished": "2026-12-10T09:00:00",
    }

    direct_purchases.load(database, direct_purchases.page([later]))

    assert rows(
        database, "select name, edb, address, city from supplier where id = :id", id=MAKPETROL
    ) == [("МАКПЕТРОЛ АД Скопје", "4030954258093", "СВ.КИРИЛ И МЕТОДИЈ 4", "СКОПЈЕ - ЦЕНТАР")]
    assert rows(
        database,
        'select name from supplier_alias where supplier_id = :id order by name collate "C"',
        id=MAKPETROL,
    ) == [
        ("МАКПЕТРОЛ АД Скопје",),
        ("МАКПЕТРОЛ Акционерско друштво за промет со нафта и нафтени деривати Скопје",),
    ]


def test_a_supplier_only_direct_purchases_name_is_kept_and_first_seen_when_one_was_reported(
    database: Engine,
) -> None:
    direct_purchases.load(
        database, *direct_purchases.case_pages("same-supplier-first", "same-supplier-again")
    )

    assert rows(
        database,
        "select id, name, edb, is_sole_trader, is_foreign, first_seen from supplier",
    ) == [
        (
            "6417078",
            "Друштво за производство, промет, трговија и услуги ВИК - ДЕНТАЛ ДОО увоз-извоз Скопје",
            None,
            False,
            False,
            date(2026, 12, 2),
        )
    ]
    assert rows(database, "select count(*) from direct_purchase where supplier_id = '6417078'") == [
        (2,)
    ]


def test_a_sole_trader_is_known_by_its_name_in_a_direct_purchase_too(database: Engine) -> None:
    sole_trader = {
        **direct_purchases.case("services"),
        "VendorName": "Трговец поединец Марко Тест ТП Скопје",
    }

    direct_purchases.load(database, direct_purchases.page([sole_trader]))

    assert rows(database, "select is_sole_trader from supplier") == [(True,)]


@pytest.mark.parametrize(
    "vendor_mb",
    [
        None,
        "",
        "0101985450012",  # Could be a person's ЕМБГ
        "3112979 450056",  # The same, typed with a space
        "4030954258093",  # A 13-digit ЕДБ: not an ЕМБС
    ],
)
def test_without_an_embs_a_direct_purchase_has_no_supplier_and_its_name_is_kept_nowhere(
    database: Engine, vendor_mb: str | None
) -> None:
    """Without a 7-digit ЕМБС the Supplier may be a natural person: neither its name nor its
    number reaches a core table, and the Direct Purchase still counts for its Buyer."""
    from_a_person = {
        **direct_purchases.case("services"),
        "VendorMB": vendor_mb,
        "VendorName": "Тест Физичколице",
        "PersonInCharge": "Тест Физичколице",
    }

    direct_purchases.load(database, direct_purchases.page([from_a_person]))

    assert rows(database, "select supplier_id, value_with_vat from direct_purchase") == [
        (None, Decimal("43400.00"))
    ]
    assert rows(database, "select count(*) from supplier") == [(0,)]
    everything = core_rows_as_json(database)
    assert "Физичколице" not in everything
    assert not vendor_mb or "".join(vendor_mb.split()) not in everything.replace(" ", "")


def test_a_recorded_direct_purchase_without_an_embs_has_no_supplier(database: Engine) -> None:
    direct_purchases.load(database, *direct_purchases.case_pages("no-embs"))

    assert rows(database, "select subject, supplier_id from direct_purchase") == [
        ("АО полиса за службено моторно возило", None)
    ]
    assert "Премиум иншуренс" not in core_rows_as_json(database)


def test_a_direct_purchase_has_its_contract_type_and_for_special_services_their_category(
    database: Engine,
) -> None:
    direct_purchases.load(
        database,
        *direct_purchases.case_pages(
            "buyer-of-a-contract", "services", "works", "special-services"
        ),
    )

    assert rows(
        database,
        "select subject, contract_type, service_category, purchased_on, value_with_vat"
        " from direct_purchase order by purchased_on",
    ) == [
        ("поправка на машина", "Works", None, date(2025, 2, 1), Decimal("4720.00")),
        (
            "угостителски услуги",
            "Services",
            "Hotel and catering services",
            date(2026, 8, 26),
            Decimal("2500.00"),
        ),
        ("авио билети", "Services", None, date(2026, 11, 12), Decimal("43400.00")),
        ("ампуларна терапија", "Goods", None, date(2026, 11, 19), Decimal("5670.00")),
    ]


def test_a_row_is_read_from_the_latest_page_with_it_and_kept_when_it_leaves_a_page(
    database: Engine,
) -> None:
    """The list goes newest first, so a row moves to the next page as rows are added."""
    coffee, under_an_agreement = direct_purchases.recorded_rows()
    direct_purchases.load(database, direct_purchases.recorded_page())
    corrected = {**coffee, "ContractPrice": 59000.0}
    next_page = direct_purchases.recorded_page().request_body.replace("start=0", "start=2")

    direct_purchases.load(
        database,
        direct_purchases.page([under_an_agreement]),  # The coffee left the first page
        direct_purchases.page([corrected], next_page),
    )

    assert rows(database, "select id, value_with_vat from direct_purchase") == [
        (COFFEE, Decimal("59000.00"))
    ]


def test_a_row_without_an_id_or_a_buyer_is_skipped(database: Engine) -> None:
    coffee = direct_purchases.recorded_rows()[0]

    direct_purchases.load(
        database,
        direct_purchases.page(
            [
                {**coffee, "Id": None},
                {**coffee, "ContractingInstitutionName": "  "},
                direct_purchases.case("services"),
            ]
        ),
    )

    assert rows(database, "select subject from direct_purchase") == [("авио билети",)]
