"""Seam 1, the normaliser: the rows of the cancellations list become cancellations, each
linked to the Tender it cancels.

Expected values are read off the recorded fixtures by hand (tests/support/cancellations.py
names them; tests/fixtures/e_nabavki/cancellation-cases/cases.json says what each case
shows). The list gives its dates in Skopje time without an offset: notice 17174/2026's
cancellation, 2026-12-07T15:46:16.797, is 14:46:16.797 UTC.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from scraper.kinds import CANCELLATIONS
from scraper.portal import DateWindow
from tests.support import cancellations
from tests.support.cancellations import cancelling, page
from tests.support.databases import rows
from tests.support.portal import RECORDING, load_recorded_notices
from tests.support.records import changed

CANCELLATION_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie-cancelation/"
LAPTOPS = UUID("9a5e6c4a-7c1f-410a-83c9-b51900f36c9a")  # 17174/2026
HYGIENE = UUID("47b34aab-1538-474c-bd1b-b51900978f19")  # 17212/2026
LABORATORY = UUID("f4894a06-d55c-4a45-add2-b51900e84627")  # 18217/2026, some Lots
OVENS = UUID("f96140b3-a126-42c8-8912-b51d0106623a")  # 21453/2026, of a copied notice
OVENS_NOTICE = UUID("0a355344-0323-409a-bffd-0d994c84c32b")  # Notice 21453/2026's Id
LAPTOPS_EXPLANATION = (
    "Во согласност со Решението на ДКЖ, во кое постапувајќи по жалбените наводи и по"
    " службена должност се поништува Решението за избор на најповолна понуда и постапката"
    " за јавна набавка согласно член 141 став (2) точка 6 од ЗЈН, Договорниот орган ја"
    " поништува постапката за јавна набавка на преносни компјутери, согласно член 114 став"
    " 1 алинеја 5 од Законот за јавни набавки."
)


def test_each_row_of_the_list_becomes_a_cancellation_with_its_reason(database: Engine) -> None:
    cancellations.load(database)

    assert rows(
        database,
        "select id, notice_number, published_at, reason_code, reason, cancels_some_lots,"
        " portal_url from cancellation order by notice_number",
    ) == [
        (
            LAPTOPS,
            "17174/2026",
            datetime(2026, 12, 7, 14, 46, 16, 797000, tzinfo=UTC),
            17,
            "оцени дека тендерската документација содржи битни пропусти или недостатоци",
            False,
            f"{CANCELLATION_PAGE}{LAPTOPS}",
        ),
        (
            HYGIENE,
            "17212/2026",
            datetime(2026, 12, 7, 14, 43, 3, 263000, tzinfo=UTC),
            10,
            "постапката ја поништува Државната комисија за жалби",
            False,
            f"{CANCELLATION_PAGE}{HYGIENE}",
        ),
        (
            LABORATORY,
            "18217/2026",
            datetime(2026, 12, 7, 14, 7, 36, 343000, tzinfo=UTC),
            16,
            "не е поднесена ниту една понуда или ниту една прифатлива понуда",
            True,  # The row doesn't say which Lots
            f"{CANCELLATION_PAGE}{LABORATORY}",
        ),
        (
            OVENS,
            "21453/2026",
            datetime(2026, 12, 11, 15, 55, 18, 560000, tzinfo=UTC),
            16,
            "не е поднесена ниту една понуда или ниту една прифатлива понуда",
            False,
            f"{CANCELLATION_PAGE}{OVENS}",
        ),
    ]


def test_a_cancellation_has_the_buyers_explanation_where_it_gave_one(database: Engine) -> None:
    cancellations.load(database)

    assert rows(database, "select notice_number, explanation from cancellation order by 1") == [
        ("17174/2026", LAPTOPS_EXPLANATION),
        ("17212/2026", None),
        ("18217/2026", None),
        ("21453/2026", None),
    ]


def test_a_cancellation_is_linked_to_the_tender_whose_notice_id_it_gives(
    database: Engine,
) -> None:
    """A real pair: notice 21453/2026 and its cancellation, whose EntityId is the notice's
    Id (the notice, in turn, links to the cancellation's page)."""
    cancellations.load(
        database, cancellations.cancelled_notice(), cancellations.case_page("whole-tender")
    )

    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21453/2026", OVENS_NOTICE)
    ]
    assert rows(database, "select id, notice_number from tender") == [(OVENS_NOTICE, "21453/2026")]


def test_a_cancellation_is_linked_to_its_tender_once_argos_has_it(database: Engine) -> None:
    cancellations.load(database, cancellations.case_page("whole-tender"))
    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21453/2026", None)
    ]

    cancellations.load(database, cancellations.cancelled_notice())

    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21453/2026", OVENS_NOTICE)
    ]


def test_where_no_tender_has_its_notice_id_a_cancellation_is_linked_by_notice_number(
    database: Engine,
) -> None:
    """The real pair, with a made-up EntityId that is no Tender's: the one Tender with the
    notice number 21453/2026 is the one, as for Contracts."""
    ovens = cancellations.case("whole-tender")
    cancellations.load(
        database,
        cancellations.cancelled_notice(),
        page([{**ovens, "EntityId": "00000000-0000-4000-8000-000000000001"}]),
    )

    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21453/2026", OVENS_NOTICE)
    ]


def test_a_notice_number_two_tenders_have_links_a_cancellation_to_neither(
    database: Engine,
) -> None:
    """Never a guess: notice 21617/2026 made up to have 21453/2026's number too."""

    def take_the_number(notice: dict[str, Any]) -> None:
        notice["DecisionNumber"] = "21453/2026"

    ovens = cancellations.case("whole-tender")
    cancellations.load(
        database,
        cancellations.cancelled_notice(),
        changed(RECORDING.notice("21617/2026"), take_the_number),
        page([{**ovens, "EntityId": "00000000-0000-4000-8000-000000000001"}]),
    )

    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21453/2026", None)
    ]


def test_a_relabelled_cancellation_is_linked_to_the_tender_it_was_pointed_at(
    database: Engine,
) -> None:
    """The test helper's stand-in pair, as the Tender page tests use it."""
    notice = RECORDING.notice("21618/2026")
    laptops, _ = cancellations.recorded_rows()
    load_recorded_notices(database)

    cancellations.load(database, page([cancelling(laptops, notice)]))

    assert rows(database, "select notice_number, tender_id from cancellation") == [
        ("21618/2026", UUID(notice.json()["Id"]))
    ]


def test_a_cancellation_follows_the_latest_page_that_lists_it(database: Engine) -> None:
    """The same row turns up on a page of the next week, with another reason."""
    laptops, _ = cancellations.recorded_rows()
    next_week = CANCELLATIONS.list_request(DateWindow(date(2026, 12, 8), date(2026, 12, 14)), 0, 2)
    cancellations.load(database)

    cancellations.load(
        database, page([{**laptops, "InformationForReasonForCancellationId": 16}], next_week.body)
    )

    assert rows(database, "select notice_number, reason_code from cancellation order by 1") == [
        ("17174/2026", 16),
        ("17212/2026", 10),
        ("18217/2026", 16),
        ("21453/2026", 16),
    ]


def test_a_cancellation_stays_when_a_later_page_no_longer_lists_it(database: Engine) -> None:
    """Rows shift between pages as the portal adds new ones, newest first, so a row gone
    from a page has most likely moved to the next."""
    _, hygiene = cancellations.recorded_rows()
    cancellations.load(database)

    cancellations.load(database, page([hygiene]))

    assert rows(database, "select notice_number from cancellation order by 1") == [
        ("17174/2026",),
        ("17212/2026",),
        ("18217/2026",),
        ("21453/2026",),
    ]


def test_a_row_without_a_notice_number_is_left_out(database: Engine) -> None:
    laptops, hygiene = cancellations.recorded_rows()

    cancellations.load(database, page([{**laptops, "ProcessNumber": None}, hygiene]))

    assert rows(database, "select notice_number from cancellation") == [("17212/2026",)]
