"""Seam 1, the `backfill` and `progress` commands, against a fake portal on a virtual clock."""

from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlalchemy import URL, Engine, text

from scraper import __main__ as command
from scraper.kinds import KINDS
from tests.support.fake_portal import DatasetPortal, Record, Seen, records
from tests.support.portal import portal_client
from tests.support.virtual_time import VirtualTimeLoop, off_any_running_loop

DAYS = [date(2026, 10, 6), date(2026, 10, 20)]
RANGE = ["2026-10-01", "2026-10-31"]


@pytest.fixture
def command_database(
    database: Engine, throwaway_database_url: URL, monkeypatch: pytest.MonkeyPatch
) -> Engine:
    monkeypatch.setenv("DATABASE_URL", throwaway_database_url.render_as_string(False))
    return database


def dataset() -> list[Record]:
    return [r for kind in KINDS for r in records(kind, DAYS, 2, ContractType=3)]


def use_portal(monkeypatch: pytest.MonkeyPatch, portal: DatasetPortal) -> None:
    def client(**options: Any) -> Any:
        return portal_client(portal, **options)

    monkeypatch.setattr(command, "PortalClient", client)


def run(*argv: str) -> int:
    return off_any_running_loop(lambda: command.main(list(argv), loop_factory=VirtualTimeLoop))


def test_the_backfill_command_fetches_the_range_and_reports_its_progress(
    command_database: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use_portal(monkeypatch, DatasetPortal(dataset()))

    assert run("backfill", *RANGE, "--max-hours", "1") == command.OK

    out = capsys.readouterr().out
    assert "Finished the range." in out
    assert "notices" in out and "2026" in out
    with command_database.connect() as connection:
        windows = connection.execute(text("select count(*) from backfill_window")).scalar_one()
    assert windows > 0

    assert run("progress") == command.OK
    report = capsys.readouterr().out
    notices = next(line for line in report.splitlines() if line.startswith("notices"))
    assert notices.split()[1:] == ["2026", "4", "4", "0"]


def test_when_the_portal_objects_the_backfill_command_says_how_to_resume(
    command_database: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(seen: Seen) -> httpx2.Response | None:
        return httpx2.Response(403) if seen.what.startswith("detail") else None

    use_portal(monkeypatch, DatasetPortal(dataset(), refuse=refuse))

    assert run("backfill", *RANGE) == command.PORTAL_STOPPED

    out = capsys.readouterr().out
    assert "403" in out
    assert "Run the same command again to resume." in out


def test_unknown_record_kinds_are_refused(command_database: Engine) -> None:
    with pytest.raises(SystemExit):
        run("backfill", *RANGE, "--kinds", "notices,tenders")


def test_when_the_database_reaches_its_limit_the_backfill_command_says_so(
    command_database: Engine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ARGOS_LOCAL_SNAPSHOTS", str(tmp_path / "snapshots"))
    use_portal(monkeypatch, DatasetPortal(dataset()))

    # Any database is bigger than 1 MB, so the first write reaches the limit.
    assert run("backfill", *RANGE, "--stop-at-mb", "1") == command.DATABASE_FULL

    out = capsys.readouterr().out
    assert "Stopped because the database reached" in out
    assert "Run the same command again to resume." in out
