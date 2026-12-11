"""Seam 1, the `notices` command: fetch a window into the snapshot log, then normalise it.

Only the network is swapped out: the command's client replays the recorded portal.
"""

import httpx2
import pytest
from sqlalchemy import URL, Engine, text

from scraper import __main__ as command
from tests.support.portal import RECORDING, portal_client, recorded_portal, replay

WINDOW = [RECORDING.window.first.isoformat(), RECORDING.window.last.isoformat()]


@pytest.fixture
def command_database(
    database: Engine, throwaway_database_url: URL, monkeypatch: pytest.MonkeyPatch
) -> Engine:
    monkeypatch.setenv("DATABASE_URL", throwaway_database_url.render_as_string(False))
    return database


def test_the_command_fetches_a_window_and_normalises_it(
    command_database: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        command, "PortalClient", lambda max_rate: recorded_portal(max_rate=max_rate)
    )

    assert command.main(["notices", *WINDOW, "--max-rate", "2"]) == command.OK

    with command_database.connect() as connection:
        entries = connection.execute(text("select count(*) from snapshot")).scalar_one()
        tenders = connection.execute(text("select notice_number from tender order by 1")).all()
        runs = connection.execute(text("select count(finished_at) from pipeline_run")).scalar_one()
    assert entries == len(RECORDING.window_exchanges)
    assert [number for (number,) in tenders] == ["21617/2026", "21618/2026", "21619/2026"]
    assert runs == 1
    assert "Pipeline run" in capsys.readouterr().out


def test_when_the_portal_objects_the_command_keeps_what_it_fetched_and_skips_the_pipeline(
    command_database: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = replay()
    blocked = RECORDING.notice("21618/2026").request_body

    def portal(request: httpx2.Request) -> httpx2.Response:
        if request.content.decode() == blocked:
            return httpx2.Response(429)
        return answer(request)

    monkeypatch.setattr(
        command,
        "PortalClient",
        lambda max_rate: portal_client(portal, page_length=RECORDING.page_length),
    )

    assert command.main(["notices", *WINDOW]) == command.PORTAL_STOPPED

    with command_database.connect() as connection:
        entries = connection.execute(text("select count(*) from snapshot")).scalar_one()
        tenders = connection.execute(text("select count(*) from tender")).scalar_one()
        runs = connection.execute(text("select count(*) from pipeline_run")).scalar_one()
    assert entries == 3  # Both list pages and the notice fetched before the refusal
    assert (tenders, runs) == (0, 0)
    assert "429" in capsys.readouterr().err


def test_a_window_that_ends_before_it_starts_is_refused(command_database: Engine) -> None:
    with pytest.raises(SystemExit):
        command.main(["notices", "2026-12-06", "2026-12-05"])
