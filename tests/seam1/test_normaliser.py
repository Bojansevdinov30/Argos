"""Seam 1, the normaliser: snapshots of notices become Buyers, Tenders and Lots.

Expected values are read off the recorded fixtures by hand. The /Date(ms)/ instants
agree with the portal's own text, e.g. "22.12.2026 во 09:00 часот" is 08:00 UTC.
"""

import copy
import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Connection, Engine, text

import pipeline
from scraper import local_store, snapshot_log
from scraper.local_store import LocalStore
from scraper.portal import SOURCE, RawResponse
from scraper.snapshot_log import ContentUnavailable
from tests.support.databases import empty_all_tables
from tests.support.portal import RECORDING, load_recorded_notices

PORTAL_PAGE = "https://e-nabavki.gov.mk/PublicAccess/home.aspx#/dossie/"
GAS_PIPELINE_DESIGN = UUID("209a17a2-d20b-46d9-a977-769d6c3275a0")  # 21619/2026
COMPUTERS = UUID("04032da8-b939-4932-b8e7-c92c4c9e93fc")  # 21618/2026
X_RAY_SUPPLIES = UUID("51f7a0fc-6be6-469e-9511-41d740d9df76")  # 21617/2026
OFFICE_SUPPLIES = UUID("2052b54b-569f-46c5-861b-a46139bfca4f")  # 21300/2026
HOSPITAL = "ЈЗУ Градска општа болница „8-ми Септември“ Скопје"
# The core tables this ticket fills, each with the order to compare their rows in.
CORE_TABLES = {"buyer": "id", "tender": "id", "lot": "tender_id, number"}


def test_each_recorded_notice_becomes_a_tender(database: Engine) -> None:
    load_recorded_notices(database)

    with database.connect() as connection:
        tenders = connection.execute(
            text(
                "select t.id, t.notice_number, b.name as buyer, t.subject, t.procedure_type,"
                " t.contract_type, t.cpv_codes, t.estimated_value, t.published_at,"
                " t.bid_deadline, t.is_divided, t.has_e_auction, t.is_framework_agreement,"
                " t.portal_url"
                " from tender t join buyer b on b.id = t.buyer_id order by t.notice_number"
            )
        ).all()

    assert [tuple(t) for t in tenders] == [
        (
            OFFICE_SUPPLIES,
            "21300/2026",
            "ЖРСМ Транспорт АД-Скопје",
            "Канцелариски материјали",
            "SimplifiedOpenProcedure",
            "Goods",
            ["30192000-1"],
            Decimal("1500000.00"),
            datetime(2026, 12, 1, 14, 25, 23, 863000, tzinfo=UTC),
            datetime(2026, 12, 21, 9, 0, tzinfo=UTC),
            False,
            False,
            True,
            f"{PORTAL_PAGE}{OFFICE_SUPPLIES}/14",
        ),
        (
            X_RAY_SUPPLIES,
            "21617/2026",
            HOSPITAL,
            "Потрошен материјал за РТГ",
            "SimplifiedOpenProcedure",
            "Goods",
            ["32354110-3"],
            None,  # The Buyer did not publish its estimate.
            datetime(2026, 12, 5, 11, 3, 12, 537000, tzinfo=UTC),
            datetime(2026, 12, 21, 8, 0, tzinfo=UTC),
            True,
            False,
            True,
            f"{PORTAL_PAGE}{X_RAY_SUPPLIES}/14",
        ),
        (
            COMPUTERS,
            "21618/2026",
            HOSPITAL,
            "Информатички системи и компјутерска опрема",
            "SimplifiedOpenProcedure",
            "Goods",
            ["30200000-1"],
            None,
            datetime(2026, 12, 5, 11, 17, 44, 970000, tzinfo=UTC),
            datetime(2026, 12, 22, 8, 0, tzinfo=UTC),
            False,
            False,
            False,
            f"{PORTAL_PAGE}{COMPUTERS}/14",
        ),
        (
            GAS_PIPELINE_DESIGN,
            "21619/2026",
            "Акционерско друштво за вршење на енергетска дејност пренос на природен гас"
            " НОМАГАС Скопје во државна сопственост",
            "Изработка на проектна документација за магистрален гасовод Делница „Гостивар-Кичево“",
            "Open",
            "Services",
            ["71322000-1", "90712100-2"],
            None,
            datetime(2026, 12, 5, 11, 18, 17, 520000, tzinfo=UTC),
            datetime(2027, 1, 4, 9, 0, tzinfo=UTC),
            False,
            False,
            False,
            f"{PORTAL_PAGE}{GAS_PIPELINE_DESIGN}/1",
        ),
    ]


def test_an_undivided_tender_has_exactly_one_lot_and_a_divided_one_has_its_own(
    database: Engine,
) -> None:
    load_recorded_notices(database)

    with database.connect() as connection:
        assert lots(connection, COMPUTERS) == [(1, "Информатички системи и компјутерска опрема")]
        assert lots(connection, X_RAY_SUPPLIES) == [
            (1, "1 Само-експандирачки васкуларен стент-систем"),
            (2, "2 Систем со одвојливи спирали во варијанти Fibered, Packing и Soft"),
            (3, "3 Билијарен дренажен катетерски систем"),
            (4, "4 Каротиден самоекспандирачки стент"),
            (5, "5 Стерилни антени за еднократна употреба"),
        ]


def test_a_tender_names_the_snapshot_it_was_read_from(database: Engine) -> None:
    load_recorded_notices(database)

    with database.connect() as connection:
        content = connection.execute(
            text(
                "select s.content from tender t join snapshot s on s.id = t.snapshot_id"
                " where t.id = :id"
            ),
            {"id": COMPUTERS},
        ).scalar_one()
    assert bytes(content) == RECORDING.notice("21618/2026").content


def test_a_buyer_is_one_buyer_however_its_name_is_written(database: Engine) -> None:
    load_recorded_notices(database)

    def respell(notice: dict[str, Any]) -> None:
        # Capitals, other punctuation, and a Latin J where the portal had Cyrillic Ј.
        notice["ContactDetails"]["ContractingInstitutionName"] = (
            "JЗУ ГРАДСКА ОПШТА БОЛНИЦА 8-ми Септември - Скопје"
        )

    record_changed(database, "21618/2026", respell)
    pipeline.run(database)

    with database.connect() as connection:
        buyers = connection.execute(
            text("select distinct buyer_id from tender where id in (:a, :b)"),
            {"a": COMPUTERS, "b": X_RAY_SUPPLIES},
        ).all()
        assert len(buyers) == 1
        assert connection.execute(text("select count(*) from buyer")).scalar_one() == 3


def test_the_same_name_at_another_address_is_another_buyer(database: Engine) -> None:
    load_recorded_notices(database)

    def move(notice: dict[str, Any]) -> None:
        notice["ContactDetails"]["ContractingInstitutionAddress"] = "ул. Друга бр. 1"

    record_changed(database, "21618/2026", move)
    pipeline.run(database)

    with database.connect() as connection:
        buyers = connection.execute(
            text("select buyer_id from tender where id in (:a, :b)"),
            {"a": COMPUTERS, "b": X_RAY_SUPPLIES},
        ).scalars()
        assert len(set(buyers)) == 2


def test_a_buyer_left_without_tenders_is_not_kept(database: Engine) -> None:
    """The core tables follow the latest snapshots, whatever earlier runs wrote."""
    load_recorded_notices(database)

    def move(notice: dict[str, Any]) -> None:
        notice["ContactDetails"]["ContractingInstitutionAddress"] = "Булевар Партизански одреди 1"

    record_changed(database, "21619/2026", move)  # The gas company's only Tender
    pipeline.run(database)

    with database.connect() as connection:
        addresses = connection.execute(
            text("select address from buyer where name like '%НОМАГАС%'")
        ).scalars()
        assert list(addresses) == ["Булевар Партизански одреди 1"]


def test_running_the_normaliser_again_on_the_same_snapshots_changes_nothing(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    before = core_tables(database)

    pipeline.run(database)
    load_recorded_notices(database)

    assert core_tables(database) == before


def test_a_later_response_supersedes_the_earlier_one_in_the_core_tables(
    database: Engine,
) -> None:
    load_recorded_notices(database)

    def drop_three_lots(notice: dict[str, Any]) -> None:
        notice["ContractSubject"]["EntityLots"] = notice["ContractSubject"]["EntityLots"][:2]

    record_changed(database, "21617/2026", drop_three_lots)
    pipeline.run(database)

    with database.connect() as connection:
        assert [number for number, _ in lots(connection, X_RAY_SUPPLIES)] == [1, 2]
        assert snapshot_log.verify(connection).intact


def test_dates_as_iso_strings_and_as_date_ms_give_the_same_instants(database: Engine) -> None:
    load_recorded_notices(database)

    def iso_dates(notice: dict[str, Any]) -> None:
        # As other endpoints send them: local time in Skopje, without an offset.
        administrative = notice["AdministrativeInformations"]
        administrative["AnnouncementDate"] = "2026-12-05T12:17:44.97"
        administrative["SubmitBidToDate"] = "2026-12-22T09:00:00"

    record_changed(database, "21618/2026", iso_dates)
    pipeline.run(database)

    with database.connect() as connection:
        dates = connection.execute(
            text("select published_at, bid_deadline from tender where id = :id"),
            {"id": COMPUTERS},
        ).one()
    assert tuple(dates) == (
        datetime(2026, 12, 5, 11, 17, 44, 970000, tzinfo=UTC),
        datetime(2026, 12, 22, 8, 0, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/Date(1797930000000)/", datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
        ("/Date(1797926400000+0100)/", datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        ("2026-12-22T09:00:00", datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        ("2026-07-22T09:00:00", datetime(2026, 7, 22, 7, 0, tzinfo=UTC)),  # Summer time
        ("2026-12-22T08:00:00Z", datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        ("/Date(-62135596800000)/", None),  # .NET's DateTime.MinValue: no date
        ("0001-01-01T00:00:00", None),
        (None, None),
    ],
    ids=[
        "date-ms",
        "date-ms-with-offset",
        "iso-local-winter",
        "iso-local-summer",
        "iso-utc",
        "date-ms-minimum",
        "iso-minimum",
        "missing",
    ],
)
def test_every_date_format_the_portal_sends_is_read(
    database: Engine, value: str | None, expected: datetime | None
) -> None:
    load_recorded_notices(database)

    def set_deadline(notice: dict[str, Any]) -> None:
        notice["AdministrativeInformations"]["SubmitBidToDate"] = value

    record_changed(database, "21618/2026", set_deadline)
    pipeline.run(database)

    with database.connect() as connection:
        deadline = connection.execute(
            text("select bid_deadline from tender where id = :id"), {"id": COMPUTERS}
        ).scalar_one()
    assert deadline == expected


def test_an_estimate_the_buyer_chose_not_to_publish_is_not_kept(database: Engine) -> None:
    load_recorded_notices(database)

    def unpublish(notice: dict[str, Any]) -> None:
        notice["ShowEstimatedValueInAnnouncement"] = False

    record_changed(database, "21300/2026", unpublish)
    pipeline.run(database)

    with database.connect() as connection:
        estimate = connection.execute(
            text("select estimated_value from tender where id = :id"), {"id": OFFICE_SUPPLIES}
        ).scalar_one()
    assert estimate is None


def test_contact_person_fields_never_reach_the_core_tables(database: Engine) -> None:
    load_recorded_notices(database)

    contact_values = {
        notice["ContactDetails"][field]
        for exchange in RECORDING.exchanges
        if isinstance(notice := exchange.json(), dict) and "ContactDetails" in notice
        for field in ("ContactPerson", "ContactPhone", "ContactEmail")
        if notice["ContactDetails"][field]
    }
    assert contact_values, "the fixtures must hold (masked) contact details to check against"

    everything = json.dumps(all_core_rows(database), ensure_ascii=False, default=str)
    assert [value for value in contact_values if value in everything] == []


def lots(connection: Connection, tender_id: UUID) -> list[tuple[int, str]]:
    rows = connection.execute(
        text("select number, subject from lot where tender_id = :id order by number"),
        {"id": tender_id},
    )
    return [(row.number, row.subject) for row in rows]


def record_changed(
    engine: Engine, notice_number: str, change: Callable[[dict[str, Any]], None]
) -> None:
    """Record a later response to a recorded notice's request, changed by `change`."""
    recorded = RECORDING.notice(notice_number)
    notice = copy.deepcopy(recorded.json())
    change(notice)
    later = RawResponse(
        SOURCE,
        recorded.url,
        recorded.request_body,
        datetime.now(UTC) + timedelta(days=1),
        json.dumps(notice, ensure_ascii=False).encode(),
    )
    with engine.begin() as connection:
        assert snapshot_log.record(connection, later) is not None


def core_tables(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    with engine.connect() as connection:
        return {
            table: [
                tuple(row)
                for row in connection.execute(text(f"select * from {table} order by {order}"))
            ]
            for table, order in CORE_TABLES.items()
        }


def all_core_rows(engine: Engine) -> dict[str, Sequence[Any]]:
    """Every row of every table but the snapshot log and the bookkeeping, as JSON."""
    with engine.connect() as connection:
        tables = connection.execute(
            text(
                "select tablename from pg_tables where schemaname = 'public'"
                " and tablename not in ('snapshot', 'alembic_version', 'pipeline_run')"
            )
        ).scalars()
        return {
            table: connection.execute(text(f"select row_to_json(t) from {table} t")).scalars().all()
            for table in tables
        }


def test_notices_kept_in_the_local_snapshot_store_are_normalised_the_same(
    database: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the database's size budget, a notice's body lives in the local store (ADR-0005)."""
    load_recorded_notices(database)
    expected = core_tables(database)
    empty_all_tables(database)
    store = tmp_path / "snapshots"
    monkeypatch.setenv(local_store.ENV, str(store))
    with database.begin() as connection:
        snapshot_log.record_many(
            connection,
            [
                RawResponse(SOURCE, x.url, x.request_body, datetime.now(UTC), x.content)
                for x in RECORDING.exchanges
            ],
            keep_locally=LocalStore(store),
        )

    pipeline.run(database)

    assert core_tables(database) == expected


def test_the_pipeline_says_where_a_notice_kept_on_another_machine_is(
    database: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with database.begin() as connection:
        exchange = RECORDING.notice("21619/2026")
        snapshot_log.record(
            connection,
            RawResponse(
                SOURCE, exchange.url, exchange.request_body, datetime.now(UTC), exchange.content
            ),
            keep_locally=LocalStore(tmp_path / "elsewhere"),
        )
    monkeypatch.setenv(local_store.ENV, str(tmp_path / "here"))

    with pytest.raises(ContentUnavailable, match="ARGOS_LOCAL_SNAPSHOTS"):
        pipeline.run(database)
