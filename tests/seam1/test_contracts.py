"""Seam 1, the normaliser: Contract records become Suppliers, Contracts, Awards, Bidders
and Offers.

Expected values are read off the recorded fixtures by hand (tests/support/contracts.py
names them; tests/fixtures/e_nabavki/contract-cases/cases.json says what each case
shows). The /Date(ms)/ instants agree with the portal's own text: notice 16185/2026's
Contract a2e2537d says it was published on "07.12.2026 16:04", which is 15:04 UTC.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine

import pipeline
from tests.support import annexes, cancellations, contracts, direct_purchases, realized_contracts
from tests.support.contracts import case, relabelled
from tests.support.databases import core_rows_as_json, rows
from tests.support.portal import RECORDING, Exchange, load_recorded_notices
from tests.support.records import changed

PORTAL_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-acpp/"
HYGIENE_LOTS_1_2 = UUID("a2e2537d-0017-4136-b8d2-232c40f3eefd")  # 16185/2026, MAK-MEDHEM
HYGIENE_LOT_3 = UUID("5c20d2fb-504c-4b87-9ad0-114f82193336")  # 16185/2026, MST
COMPUTERS = UUID("04032da8-b939-4932-b8e7-c92c4c9e93fc")  # Notice 21618/2026, undivided
INFECTIOUS_DISEASES_CLINIC = "ЈЗУ Клиника за инфективни болести и фебрилни состојби - Скопје"
TOZ_MK = "5774969"  # Spelled with ДООЕЛ in one record and with ДОО in another
LSG = "x-080739007"  # The foreign Supplier of a joint Offer, without a 7-digit ЕМБС
STRABAG = "x-FN61689W"  # A foreign Bidder whose registration number is "FN61689 w"
SPEKTARTERMO = "Друштво за градежништво и градежно занаетчиски работи СПЕКТАРТЕРМО ДОО Скопје"
MASHINOKOP = (
    "Друштво за изведување на градежни и рударски работи МАШИНОКОП ГРУПАЦИЈА ДООЕЛ Кавадарци"
)
BAUER = "Друштво за градежништво,трговија и услуги БАУЕР БГ ДООЕЛ Скопје"
LSG_BRANCH = (
    "Подружница на странско трговско друштво ЛСГ БИЛДИНГ СОЛУШНС д.о.о.Загреб Хрватска"
    " - Подружница Скопје"
)
# Every core table, each with the order to compare its rows in.
CORE_TABLES = {
    "buyer": "id",
    "tender": "id",
    "lot": "tender_id, number",
    "supplier": "id",
    "supplier_alias": "supplier_id, name",
    "contract": "id",
    "award": "contract_id, lot_number",
    "bidder": "contract_id, supplier_id, role",
    "offer": "contract_id, lot_number, supplier_id",
    "annex": "id",
    "realized_contract": "id",
    "cancellation": "id",
    "direct_purchase": "id",
    "call_off": "id",
}


def test_each_recorded_contract_becomes_a_contract_with_its_buyer_supplier_values_and_dates(
    database: Engine,
) -> None:
    contracts.load(database, *contracts.recorded_contracts())

    assert rows(
        database,
        "select c.id, c.notice_number, b.name, s.name, c.subject, c.contract_number,"
        " c.signed_on, c.published_at, c.value_with_vat, c.value_without_vat,"
        " c.is_framework_agreement, c.portal_url"
        " from contract c join buyer b on b.id = c.buyer_id"
        " join supplier s on s.id = c.supplier_id order by c.contract_number",
    ) == [
        (
            HYGIENE_LOTS_1_2,
            "16185/2026",
            INFECTIOUS_DISEASES_CLINIC,
            "Друштво за трговија и услуги МАК-МЕДХЕМ ДОО Скопје",
            "Помошни с-ва за хигиена",
            "0507-257/21",
            date(2026, 11, 12),
            datetime(2026, 12, 7, 15, 4, 21, 207000, tzinfo=UTC),
            Decimal("3458497.40"),
            Decimal("2930930.00"),
            False,
            f"{PORTAL_PAGE}{HYGIENE_LOTS_1_2}",
        ),
        (
            HYGIENE_LOT_3,
            "16185/2026",
            INFECTIOUS_DISEASES_CLINIC,
            "Друштво за трговија и услуги МСТ - МЕДИЦИНСКИ СИСТЕМИ И ТЕХНОЛОГИИ ДООЕЛ Скопје",
            "Помошни с-ва за хигиена",
            "0507-257/22",
            date(2026, 11, 12),
            datetime(2026, 12, 7, 15, 0, 14, 73000, tzinfo=UTC),
            Decimal("1772183.00"),
            Decimal("1501850.00"),
            False,
            f"{PORTAL_PAGE}{HYGIENE_LOT_3}",
        ),
    ]


def test_a_contract_has_its_duration_as_signed(database: Engine) -> None:
    contracts.load(
        database,
        case("awarded-the-higher-of-two-offers"),
        case("several-lots"),
        *contracts.recorded_contracts(),
    )

    assert rows(
        database,
        "select notice_number, contract_number, duration_months, duration_days, starts_on,"
        " ends_on from contract order by 1, 2",
    ) == [
        ("16185/2026", "0507-257/21", 12, 365, None, None),
        ("16185/2026", "0507-257/22", 12, 365, None, None),
        ("16612/2026", "05-358", 12, 365, date(2026, 11, 2), date(2027, 11, 1)),
        ("18807/2026", "Су-02.бр.661/26", 7, None, None, None),
    ]


def test_a_contract_has_its_tenders_procedure_type_as_notices_name_it(database: Engine) -> None:
    contracts.load(
        database,
        case("unit-prices"),
        case("awarded-the-higher-of-two-offers"),
        case("realized-in-part"),
    )

    assert rows(database, "select notice_number, procedure_type from contract order by 1") == [
        ("16612/2026", "LowEstimatedValueProcedure"),
        ("16970/2026", "Open"),
        ("18487/2026", "SimplifiedOpenProcedure"),
    ]


@pytest.mark.parametrize(
    ("procedure_type_id", "words", "procedure_type"),
    [
        (
            7,
            "Постапка со преговарање без претходно објавување на оглас",
            "ProcedureForTalkingWithoutPreviousAnnouncement",
        ),
        (9, "Оглас за воспоставување на квалификациски систем", "QualificationSystem"),
        (17, "Посебни услуги", "SpecialServices"),
        (99, "Нова  постапка", "Нова постапка"),  # A code Argos doesn't know: in words
        (None, None, None),
    ],
)
def test_a_procedure_type_no_recorded_notice_names_is_known_by_its_words(
    database: Engine, procedure_type_id: int | None, words: str | None, procedure_type: str | None
) -> None:
    def name_the_procedure(record: dict[str, Any]) -> None:
        record.update(TypeOfProcedureId=procedure_type_id, TypeOfProcedure=words)

    contracts.load(database, changed(case("unit-prices"), name_the_procedure))

    assert rows(database, "select procedure_type from contract") == [(procedure_type,)]


def test_a_framework_agreement_is_marked_as_one(database: Engine) -> None:
    contracts.load(database, case("framework-agreement"), case("sole-trader"))

    assert rows(
        database, "select notice_number, is_framework_agreement from contract order by 1"
    ) == [("13662/2026", False), ("19010/2026", True)]


def test_a_supplier_is_one_supplier_per_embs_with_every_spelling_as_an_alias(
    database: Engine,
) -> None:
    contracts.load(database, case("several-lots"), case("another-spelling"))

    assert rows(
        database,
        "select id, name, edb, address, city, is_sole_trader, is_foreign, first_seen"
        " from supplier where id = :id",
        id=TOZ_MK,
    ) == [
        (
            TOZ_MK,
            # The latest record's spelling, from its Bidder list
            "Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје",
            "4030003482104",
            "ЉУБО ЗДРАВКОВСКИ - ОРЛОВ 18",
            "СКОПЈЕ - ЦЕНТАР",
            False,
            False,
            date(2026, 12, 3),  # When the earlier record was published
        )
    ]
    assert rows(
        database,
        'select name from supplier_alias where supplier_id = :id order by name collate "C"',
        id=TOZ_MK,
    ) == [
        ("Друштво за внатрешна и надворешна трговија ТОЗ-МК ДОО Скопје",),
        ("Друштво за внатрешна и надворешна трговија ТОЗ-МК ДООЕЛ Скопје",),
    ]
    # The same Supplier: a Bidder in one Tender, and the Supplier in the other.
    assert rows(
        database,
        "select c.notice_number, 'bidder' from bidder b join contract c on c.id = b.contract_id"
        " where b.supplier_id = :id union all"
        " select notice_number, 'supplier' from contract where supplier_id = :id order by 1, 2",
        id=TOZ_MK,
    ) == [("18085/2026", "bidder"), ("18085/2026", "supplier"), ("18807/2026", "bidder")]


def test_a_sole_trader_is_flagged(database: Engine) -> None:
    contracts.load(database, case("sole-trader"), case("several-lots"))

    flags = dict(rows(database, "select id, is_sole_trader from supplier"))
    assert flags["7075839"] is True  # Трговец поединец за угостителство ТП ОБЛАЧЕ ЛЕ БЕЛО ...
    assert flags["6115144"] is False  # ... ОФИС ПЛУС ДООЕЛ
    assert sum(flags.values()) == 1


@pytest.mark.parametrize(
    ("name", "is_sole_trader"),
    [
        ("ТП ПЕКАРА ЗЛАТНО ЗРНО Битола", True),
        ("Трговец-поединец ЗЛАТНО ЗРНО Битола", True),
        ("ТРГОВЕЦ ПОЕДИНЕЦ ЗЛАТНО ЗРНО Битола", True),
        ("Друштво СТП ГРАДБА ДООЕЛ Битола", False),
        ("Друштво за трговија ЗЛАТНО ЗРНО ДООЕЛ Битола", False),
    ],
)
def test_a_sole_trader_is_known_by_its_name(
    database: Engine, name: str, is_sole_trader: bool
) -> None:
    def rename(record: dict[str, Any]) -> None:
        record["Information"]["VendorName"] = name
        record["Information"]["VendorOfferers"][0]["Name"] = name

    contracts.load(database, changed(case("sole-trader"), rename))

    assert rows(database, "select is_sole_trader from supplier") == [(is_sole_trader,)]


def test_foreign_bidders_are_kept_and_flagged_with_a_key_that_is_not_an_embs(
    database: Engine,
) -> None:
    contracts.load(database, case("group-bid-with-a-foreign-bidder"))

    assert rows(
        database, "select id, name, edb, is_foreign from supplier where is_foreign order by id"
    ) == [
        (LSG, "LSG Building Solutions d.o.o.", "HR94444466973", True),
        (STRABAG, "STRABAG AG", "4030007640944", True),
    ]
    assert rows(database, "select supplier_id from contract") == [(LSG,)]


def test_the_bidders_of_a_joint_offer_are_recorded_with_its_members(database: Engine) -> None:
    contracts.load(database, case("group-bid-with-a-foreign-bidder"))

    assert rows(
        database,
        "select s.id, s.name, b.role from bidder b join supplier s on s.id = b.supplier_id"
        " order by b.role, s.id",
    ) == [
        ("4265939", SPEKTARTERMO, "bidder"),
        (LSG, "LSG Building Solutions d.o.o.", "bidder"),
        (STRABAG, "STRABAG AG", "bidder"),
        ("5838410", MASHINOKOP, "group_member"),
        ("6059376", BAUER, "group_member"),
        ("7044097", LSG_BRANCH, "group_member"),
    ]


def test_a_subcontractor_is_recorded(database: Engine) -> None:
    contracts.load(database, case("subcontractor"))

    assert rows(database, "select supplier_id, role from bidder order by role, supplier_id") == [
        ("6090958", "bidder"),
        ("6737005", "bidder"),
        ("5994381", "subcontractor"),
    ]


def test_a_group_member_without_a_seven_digit_embs_is_left_out(database: Engine) -> None:
    """Its number field could hold a person's ЕМБГ, and its name a person's name."""

    def make_a_member_a_person(record: dict[str, Any]) -> None:
        member = record["Information"]["GroupBidMembers"]["GroupEoMembers"][0]
        member["Embg"] = "0000000000000"  # 13 digits, as a person's ЕМБГ has

    contracts.load(
        database, changed(case("group-bid-with-a-foreign-bidder"), make_a_member_a_person)
    )

    assert rows(
        database, "select supplier_id from bidder where role = 'group_member' order by 1"
    ) == [
        ("5838410",),
        ("7044097",),
    ]
    assert rows(database, "select count(*) from supplier where name like '%БАУЕР%'") == [(0,)]


def test_a_number_that_could_be_a_persons_embg_is_never_stored_or_used_as_a_key(
    database: Engine,
) -> None:
    """Made-up ЕМБГ-shaped numbers (13 digits, the first seven a date of birth) in every
    number field a record has: none reaches a core table, and every party is still
    recorded, keyed by its name where its number was the ЕМБГ."""
    supplier_embg, strabag_embg, spektartermo_embg, member_embg = (
        "0101985450012",
        "1502990450034",
        "3112979 450056",  # With a space, as it might be typed
        "2803001450078",
    )

    def give_persons_numbers(record: dict[str, Any]) -> None:
        information = record["Information"]
        lsg, strabag, spektartermo = information["VendorOfferers"]
        information["VendorEmb"] = lsg["Embs"] = supplier_embg
        strabag["TaxNumber"] = strabag_embg
        spektartermo["Embs"] = spektartermo["TaxNumber"] = spektartermo_embg
        information["GroupBidMembers"]["GroupEoMembers"][0]["Embg"] = member_embg

    contracts.load(database, changed(case("group-bid-with-a-foreign-bidder"), give_persons_numbers))

    everything = core_rows_as_json(database)
    numbers = {supplier_embg, strabag_embg, spektartermo_embg, member_embg}
    assert [n for n in numbers | {n.replace(" ", "") for n in numbers} if n in everything] == []
    assert sorted(
        rows(
            database,
            "select s.name, s.edb, s.is_foreign, b.role, s.id like 'n-%'"
            " from bidder b join supplier s on s.id = b.supplier_id",
        )
    ) == [
        ("LSG Building Solutions d.o.o.", "HR94444466973", True, "bidder", True),
        ("STRABAG AG", None, True, "bidder", False),
        (SPEKTARTERMO, None, False, "bidder", True),
        (MASHINOKOP, None, False, "group_member", False),
        (LSG_BRANCH, None, False, "group_member", False),
    ]
    assert rows(
        database, "select s.name from contract c join supplier s on s.id = c.supplier_id"
    ) == [("LSG Building Solutions d.o.o.",)]


@pytest.mark.parametrize(
    ("vendor_emb", "is_foreign"),
    [
        (None, False),
        ("", False),
        ("0101985450012", False),  # Could be a person's ЕМБГ, so it counts as no number
        ("FN61689 w", True),
    ],
)
def test_a_supplier_no_bidder_list_names_is_foreign_only_with_a_number_that_is_not_an_embs(
    database: Engine, vendor_emb: str | None, is_foreign: bool
) -> None:
    """Not knowing is not foreign."""

    def leave_the_supplier_out_of_the_bidders(record: dict[str, Any]) -> None:
        information = record["Information"]
        information["VendorEmb"] = vendor_emb
        information["VendorOfferers"] = [
            bidder for bidder in information["VendorOfferers"] if bidder["Embs"] != "6110428"
        ]

    contracts.load(
        database,
        changed(case("awarded-the-higher-of-two-offers"), leave_the_supplier_out_of_the_bidders),
    )

    assert rows(
        database, "select s.is_foreign from contract c join supplier s on s.id = c.supplier_id"
    ) == [(is_foreign,)]


def test_bidders_are_exact_per_lot_only_when_the_tender_is_undivided(database: Engine) -> None:
    """The Bidder list of a Contract of several Lots spans them all: of the seven Bidders
    of notice 18807/2026's Lots 1-3, the record doesn't say who bid for which."""
    contracts.load(database, case("several-lots"), case("awarded-the-higher-of-two-offers"))

    assert rows(
        database,
        "select c.notice_number, c.bidders_exact_per_lot, count(b.supplier_id)"
        " from contract c join bidder b on b.contract_id = c.id"
        " group by c.notice_number, c.bidders_exact_per_lot order by 1",
    ) == [("16612/2026", True, 2), ("18807/2026", False, 7)]


def test_bidders_are_not_exact_per_lot_when_the_record_doesnt_say_the_tender_is_undivided(
    database: Engine,
) -> None:
    def forget_whether_the_tender_is_divided(record: dict[str, Any]) -> None:
        del record["IsDividable"]

    contracts.load(
        database,
        changed(case("awarded-the-higher-of-two-offers"), forget_whether_the_tender_is_divided),
    )

    assert rows(database, "select bidders_exact_per_lot from contract") == [(False,)]
    # So the other Bidder's offer is no longer known.
    assert offers(database) == [
        ("16612/2026", 1, "6110428", Decimal("376991.34"), "contract_value"),
    ]


def test_an_undivided_tenders_contract_has_one_award_from_the_records_own_figures(
    database: Engine,
) -> None:
    contracts.load(database, case("awarded-the-higher-of-two-offers"))

    assert awards(database) == [
        (
            "16612/2026",
            1,
            "Мебел за опремување на занимални",
            2,
            Decimal("376991.34"),
            Decimal("238000.00"),
            False,
        )
    ]


def test_a_contract_of_several_lots_has_an_award_for_each(database: Engine) -> None:
    contracts.load(database, case("several-lots"))

    assert awards(database) == [
        (
            "18807/2026",
            1,
            "Производи од хартија",
            7,
            Decimal("139550.00"),
            Decimal("105319.45"),
            False,
        ),
        ("18807/2026", 2, "Прибор за архивирање", 5, Decimal("8710.00"), Decimal("6206.25"), False),
        ("18807/2026", 3, "Канцелариски прибор", 3, Decimal("10820.00"), Decimal("7053.91"), False),
    ]


def test_offers_that_are_unit_prices_are_flagged_and_give_no_offers(database: Engine) -> None:
    """Electricity: one offer of 6.38 denars, per kWh, for a Contract of 7,000,000."""
    contracts.load(database, case("unit-prices"))

    assert awards(database) == [
        (
            "16970/2026",
            1,
            "Набавка на електрична енергија",
            1,
            Decimal("6.38"),
            Decimal("6.38"),
            True,
        )
    ]
    assert offers(database) == []


def test_a_lot_whose_offers_are_unit_prices_is_flagged_on_its_own_and_gives_no_offers(
    database: Engine,
) -> None:
    """A made-up mix: Lot 2's one offer of 6.38 is a price per unit, beside two Lots priced
    whole. With a Lot in unit prices the Contract's value is no sum of offers, so Lot 1's
    two offers stay unattributed, although its lower one and Lot 3's add up to the value."""

    def mix_in_a_lot_of_unit_prices(record: dict[str, Any]) -> None:
        lot_1, lot_2, lot_3 = record["Lots"]
        lot_1.update(NumberOfOffers=2, HighestOfferValue=1000000.0, LowestOfferValue=900000.0)
        lot_2.update(NumberOfOffers=1, HighestOfferValue=6.38, LowestOfferValue=6.38)
        lot_3.update(NumberOfOffers=1, HighestOfferValue=150000.0, LowestOfferValue=150000.0)
        record["Information"]["AssignedValueWithoutVat"] = 1050000.0

    contracts.load(database, changed(case("several-lots"), mix_in_a_lot_of_unit_prices))

    assert unit_price_flags(database) == [(1, False), (2, True), (3, False)]
    assert offers(database) == [("18807/2026", 3, "6115144", Decimal("150000.00"), "only_offer")]


def test_a_lot_with_unknown_offers_does_not_stop_the_others_being_judged(
    database: Engine,
) -> None:
    def leave_lot_1s_offers_unknown(record: dict[str, Any]) -> None:
        lot_1, lot_2, lot_3 = record["Lots"]
        lot_1.update(NumberOfOffers=2, HighestOfferValue=0.0, LowestOfferValue=0.0)
        lot_2.update(NumberOfOffers=1, HighestOfferValue=6.38, LowestOfferValue=6.38)
        lot_3.update(NumberOfOffers=1, HighestOfferValue=150000.0, LowestOfferValue=150000.0)
        record["Information"]["AssignedValueWithoutVat"] = 7900000.0

    contracts.load(database, changed(case("several-lots"), leave_lot_1s_offers_unknown))

    assert unit_price_flags(database) == [(1, False), (2, True), (3, False)]
    assert offers(database) == [("18807/2026", 3, "6115144", Decimal("150000.00"), "only_offer")]


def test_a_lots_only_offer_is_the_suppliers(database: Engine) -> None:
    """Even where it isn't the Contract's value: a framework agreement's value is its ceiling."""
    contracts.load(database, case("framework-agreement"), *contracts.recorded_contracts())

    assert offers(database) == [
        ("16185/2026", 1, "7440111", Decimal("1382430.00"), "only_offer"),
        ("16185/2026", 2, "7440111", Decimal("1548500.00"), "only_offer"),
        ("16185/2026", 3, "7189265", Decimal("1501850.00"), "only_offer"),
        ("19010/2026", 1, "7362803", Decimal("73050.00"), "only_offer"),
    ]


def test_when_the_contract_value_is_the_higher_of_two_offers_both_offers_are_known(
    database: Engine,
) -> None:
    contracts.load(database, case("awarded-the-higher-of-two-offers"))

    assert offers(database) == [
        ("16612/2026", 1, "4736915", Decimal("238000.00"), "other_of_two"),
        ("16612/2026", 1, "6110428", Decimal("376991.34"), "contract_value"),  # The Supplier
    ]


def test_when_the_contract_value_is_the_lower_of_two_offers_both_offers_are_known(
    database: Engine,
) -> None:
    contracts.load(database, case("awarded-the-lower-of-two-offers"))

    assert offers(database) == [
        ("19643/2026", 1, "4057643", Decimal("1506630.00"), "contract_value"),  # The Supplier
        ("19643/2026", 1, "5562295", Decimal("1589080.00"), "other_of_two"),
    ]


@pytest.mark.parametrize("name", ["awarded-value-matches-no-offer", "subcontractor"])
def test_when_the_contract_value_matches_no_offer_no_offer_is_stored(
    database: Engine, name: str
) -> None:
    contracts.load(database, case(name))

    assert offers(database) == []


def test_a_contract_value_rounded_to_whole_denars_still_matches_an_offer(
    database: Engine,
) -> None:
    """The joint Offer was 1,070,166,218.11; the Contract says 1,070,166,218.00. Of
    its three offers only the Supplier's is known."""
    contracts.load(database, case("group-bid-with-a-foreign-bidder"))

    assert offers(database) == [
        ("23424/2025", 1, LSG, Decimal("1070166218.11"), "contract_value"),
    ]


def test_a_contract_of_several_lots_gives_offers_when_one_sum_of_offers_is_its_value(
    database: Engine,
) -> None:
    """Lots 1-3's lowest offers add up to the Contract's 118,579.61, and no other choice of
    a highest or lowest offer per Lot does."""
    contracts.load(database, case("several-lots"))

    assert offers(database) == [
        ("18807/2026", 1, "6115144", Decimal("105319.45"), "contract_value"),
        ("18807/2026", 2, "6115144", Decimal("6206.25"), "contract_value"),
        ("18807/2026", 3, "6115144", Decimal("7053.91"), "contract_value"),
    ]


def test_when_two_sums_of_offers_give_the_contract_value_neither_is_taken(
    database: Engine,
) -> None:
    def make_two_sums_match(record: dict[str, Any]) -> None:
        lot_1, lot_2, lot_3 = record["Lots"]
        lot_1.update(NumberOfOffers=2, HighestOfferValue=200.0, LowestOfferValue=100.0)
        lot_2.update(NumberOfOffers=2, HighestOfferValue=200.0, LowestOfferValue=100.0)
        lot_3.update(NumberOfOffers=1, HighestOfferValue=50.0, LowestOfferValue=50.0)
        record["Information"]["AssignedValueWithoutVat"] = 350.0  # 200 + 100 + 50, either way

    contracts.load(database, changed(case("several-lots"), make_two_sums_match))

    assert offers(database) == [("18807/2026", 3, "6115144", Decimal("50.00"), "only_offer")]


def test_when_a_lots_highest_and_lowest_offer_are_equal_every_offer_has_that_price(
    database: Engine,
) -> None:
    def make_offers_equal(record: dict[str, Any]) -> None:
        record["Information"].update(HighestOfferValue=434000.0, LowestOfferValue=434000.0)

    contracts.load(database, changed(case("subcontractor"), make_offers_equal))

    assert offers(database) == [
        ("16006/2026", 1, "6090958", Decimal("434000.00"), "other_of_two"),
        ("16006/2026", 1, "6737005", Decimal("434000.00"), "equal_offers"),  # The Supplier
    ]


def test_zero_offer_figures_mean_unknown(database: Engine) -> None:
    def zero_the_figures(record: dict[str, Any]) -> None:
        record["Information"].update(HighestOfferValue=0.0, LowestOfferValue=0.0)

    contracts.load(database, changed(case("awarded-the-higher-of-two-offers"), zero_the_figures))

    assert awards(database) == [
        ("16612/2026", 1, "Мебел за опремување на занимални", 2, None, None, False)
    ]
    assert offers(database) == []


def test_dates_as_iso_strings_and_as_date_ms_give_the_same_dates(database: Engine) -> None:
    def iso_dates(record: dict[str, Any]) -> None:
        # As other endpoints send them: local time in Skopje, without an offset.
        record["AnnouncementDate"] = "2026-12-07T16:04:21.207"
        record["Information"]["AssignementDate"] = "2026-11-12T00:00:00"

    [lots_1_2, _] = contracts.recorded_contracts()
    contracts.load(database, changed(lots_1_2, iso_dates))

    assert rows(database, "select signed_on, published_at from contract") == [
        (date(2026, 11, 12), datetime(2026, 12, 7, 15, 4, 21, 207000, tzinfo=UTC))
    ]


def test_a_contract_is_linked_to_its_tender_once_argos_has_it(database: Engine) -> None:
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))
    assert rows(database, "select notice_number, tender_id from contract") == [("21618/2026", None)]

    load_recorded_notices(database)

    assert rows(database, "select notice_number, tender_id from contract") == [
        ("21618/2026", COMPUTERS)
    ]


def test_a_buyer_with_contracts_but_no_tenders_is_kept(database: Engine) -> None:
    load_recorded_notices(database)
    contracts.load(database, case("awarded-the-higher-of-two-offers"))
    pipeline.run(database)

    assert rows(
        database,
        "select b.name from buyer b join contract c on c.buyer_id = b.id",
    ) == [("Детска градинка Раде Јовчевски Корчагин - Скопје",)]
    assert rows(database, "select count(*) from buyer") == [(4,)]  # The notices' three too


def test_a_buyer_keeps_its_name_and_category_from_its_notices(database: Engine) -> None:
    """A Contract record only adds a Buyer that no notice gives."""
    load_recorded_notices(database)
    [(buyer_id, name, address, city, category)] = rows(
        database,
        "select b.id, b.name, b.address, b.city, b.category"
        " from buyer b join tender t on t.buyer_id = b.id where t.id = :id",
        id=COMPUTERS,
    )

    def make_it_that_buyers_spelled_otherwise(record: dict[str, Any]) -> None:
        record["ContactDetails"].update(
            ContractingInstitutionName=name.upper(),
            ContractingInstitutionAddress=address,
            ContractingInstitutionCity=city,
            ContractingInstitutionCategory="Друга категорија",
        )

    contracts.load(
        database,
        changed(case("awarded-the-higher-of-two-offers"), make_it_that_buyers_spelled_otherwise),
    )
    pipeline.run(database)

    assert rows(
        database,
        "select b.id, b.name, b.category from contract c join buyer b on b.id = c.buyer_id",
    ) == [(buyer_id, name, category)]


def test_running_the_normaliser_again_on_the_same_snapshots_changes_nothing(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    contracts.load(database, *every_kind())
    before = core_tables(database)
    assert all(before.values()), "every core table must have rows for this test to mean much"
    assert linked(database) == {"annex": 1, "realized_contract": 2, "cancellation": 2}
    assert rows(
        database,
        "select"
        " count(*) filter (where exists (select from contract c where c.buyer_id = d.buyer_id)),"
        " count(*) filter"
        " (where exists (select from contract c where c.supplier_id = d.supplier_id))"
        " from direct_purchase d",
    ) == [(4, 1)], "Direct Purchases must share Buyers and a Supplier with Contracts"
    assert rows(
        database,
        "select count(framework_agreement_id),"
        " count(*) filter (where exists (select from contract c where c.buyer_id = o.buyer_id)),"
        " count(*) filter"
        " (where exists (select from contract c where c.supplier_id = o.supplier_id))"
        " from call_off o",
    ) == [(1, 3, 2)], "Contracts under framework agreements must share them too, one linked"

    pipeline.run(database)
    contracts.load(database, *every_kind())

    assert core_tables(database) == before


def test_a_later_record_supersedes_the_earlier_one_in_the_core_tables(database: Engine) -> None:
    """Spellings, Bidders and Suppliers that no current record names any more are gone."""
    contracts.load(database, case("awarded-the-higher-of-two-offers"))

    def change_the_bidders(record: dict[str, Any]) -> None:
        information = record["Information"]
        information["VendorName"] = "ДИГИТ ЕКСПРЕС ММ ДООЕЛ Скопје"
        information["VendorOfferers"] = information["VendorOfferers"][:1]
        information["VendorOfferers"][0]["Name"] = "ДИГИТ ЕКСПРЕС ММ ДООЕЛ Скопје"

    contracts.load(database, changed(case("awarded-the-higher-of-two-offers"), change_the_bidders))

    assert rows(database, "select id, name from supplier") == [
        ("6110428", "ДИГИТ ЕКСПРЕС ММ ДООЕЛ Скопје")
    ]
    assert rows(database, "select supplier_id, name from supplier_alias") == [
        ("6110428", "ДИГИТ ЕКСПРЕС ММ ДООЕЛ Скопје")
    ]
    assert rows(database, "select supplier_id from bidder") == [("6110428",)]
    # The Supplier's Offer is still the Contract's value; the other Bidder is no longer known.
    assert offers(database) == [
        ("16612/2026", 1, "6110428", Decimal("376991.34"), "contract_value"),
    ]


def test_contact_and_personal_fields_never_reach_the_core_tables(database: Engine) -> None:
    """The fixtures' masked placeholders, and distinct made-up values put in every personal
    field of a record: none of them may turn up in any core table."""
    made_up = {
        "ContactPerson": "Тест Контактлице",
        "ContactPhone": "+389 2 555 0101",
        "ContactEmail": "contact.person@example.org",
        "ContactFax": "+389 2 555 0102",
        "AuthorizedPersonFullName": "Тест Овластенлице",
        "AuthorizedPersonEmail": "authorised.person@example.org",
        "AuthorizedPersonPhone": "+389 2 555 0103",
        "Phone": "+389 70 555 0104",
        "Fax": "+389 2 555 0105",
        "Email": "bidder.office@example.org",
        "Mobile": "+389 71 555 0106",
        "FullName": "Тест Сопственик",
        "SurName": "Тестовски",
        "Username": "test.username",
        "PersonInCharge": "Тест Одговорнолице",  # In the rows of the Direct Purchases list
    }

    def fill_personal_fields(value: Any) -> None:
        if isinstance(value, dict):
            for key in value:
                if key in made_up:
                    value[key] = made_up[key]
                else:
                    fill_personal_fields(value[key])
        elif isinstance(value, list):
            for item in value:
                fill_personal_fields(item)

    exchanges = [
        changed(case("group-bid-with-a-foreign-bidder"), fill_personal_fields),
        changed(case("subcontractor"), fill_personal_fields),
        *(case(name) for name in contracts.CASE_NAMES if name != "subcontractor"),
        *contracts.recorded_contracts(),
        *(changed(annex, fill_personal_fields) for annex in annexes.every_annex()),
        *(
            changed(report, fill_personal_fields)
            for report in realized_contracts.every_realized_contract()
        ),
        *(changed(page, fill_personal_fields) for page in direct_purchases.every_page()),
    ]
    contracts.load(database, *exchanges)
    assert rows(
        database,
        "select (select count(*) from annex), (select count(*) from realized_contract),"
        " (select count(*) from realized_contract where contract_id is not null),"
        " (select count(*) from direct_purchase), (select count(*) from call_off)",
    ) == [(5, 5, 2, 12, 4)]

    filled = changed(case("subcontractor"), fill_personal_fields).json()
    assert filled["Information"]["BeneficialOwners"], "the record must name Beneficial Owners"
    assert filled["Information"]["GroupBidMembers"]["SubcontractorMembers"][0]["SurName"]
    placeholders = {value for exchange in exchanges for value in personal_values(exchange.json())}
    assert {"Маскирано Лице", "000 000 000", "masked@example.invalid"} <= placeholders
    everything = core_rows_as_json(database)
    assert [value for value in placeholders | set(made_up.values()) if value in everything] == []


def personal_values(value: Any, key: str | None = None) -> set[str]:
    """Every value of a personal field in the record, and every non-ЕМБС Embg."""
    personal = {
        "ContactPerson", "ContactPhone", "ContactEmail", "ContactFax", "AuthorizedPersonFullName",
        "AuthorizedPersonEmail", "AuthorizedPersonPhone", "Phone", "Fax", "Email", "Mobile",
        "FullName", "SurName", "Username", "PersonInCharge",
    }  # fmt: skip
    if isinstance(value, dict):
        return {found for name, item in value.items() for found in personal_values(item, name)}
    if isinstance(value, list):
        return {found for item in value for found in personal_values(item, key)}
    if (
        isinstance(value, str)
        and value
        and (key in personal or (key == "Embg" and len(value) != 7))
    ):
        return {value}
    return set()


def awards(engine: Engine) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select c.notice_number, a.lot_number, a.subject, a.number_of_offers, a.highest_offer,"
        " a.lowest_offer, a.offers_are_unit_prices"
        " from award a join contract c on c.id = a.contract_id order by 1, 2",
    )


def unit_price_flags(engine: Engine) -> list[tuple[Any, ...]]:
    return rows(engine, "select lot_number, offers_are_unit_prices from award order by 1")


def offers(engine: Engine) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select c.notice_number, o.lot_number, o.supplier_id, o.price, o.source"
        " from offer o join contract c on c.id = o.contract_id order by 1, 2, 3",
    )


def every_kind() -> list[Exchange]:
    """A record of every kind the normaliser reads, some of them linked to each other: every
    recorded Contract, Annex, realized-Contract record, page of cancellations and page of
    the Direct Purchases list, and the notice of a cancellation case, with one Annex pointed
    at a Contract and one cancellation at a recorded notice. Four Direct Purchases are by the
    Buyer of a Contract, and one from the Supplier of another. Of the four Contracts concluded
    under framework agreements, three are by Buyers of Contracts, two from Suppliers of
    Contracts, and one is linked to its framework agreement."""
    laptops, hygiene = cancellations.recorded_rows()
    return [
        *contracts.every_contract(),
        *(annexes.case(name) for name in annexes.CASE_NAMES),
        annexes.recorded("20643/2025"),
        annexes.annexing(annexes.recorded("16638/2025"), case("awarded-the-higher-of-two-offers")),
        *realized_contracts.every_realized_contract(),  # Two of them report on contract cases
        cancellations.page(
            [cancellations.cancelling(laptops, RECORDING.notice("21618/2026")), hygiene]
        ),
        *(cancellations.case_page(name) for name in cancellations.CASE_NAMES),
        cancellations.cancelled_notice(),  # The whole-tender case's notice
        *direct_purchases.every_page(),  # Some by Buyers and from Suppliers of Contracts
        direct_purchases.recorded_framework_agreement(),
    ]


def linked(engine: Engine) -> dict[str, int]:
    """How many Annexes, realized-Contract reports and cancellations are linked."""
    ((annex, realized_contract, cancellation),) = rows(
        engine,
        "select (select count(contract_id) from annex),"
        " (select count(contract_id) from realized_contract),"
        " (select count(tender_id) from cancellation)",
    )
    return {"annex": annex, "realized_contract": realized_contract, "cancellation": cancellation}


def core_tables(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    return {
        table: rows(engine, f"select * from {table} order by {order}")
        for table, order in CORE_TABLES.items()
    }
