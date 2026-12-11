"""A fake e-nabavki holding a made-up dataset, for testing the backfill.

It answers the requests the real portal answers, the way the real portal does: list
pages filtered by the search model's period and paged by DataTables' start and
length, newest first; detail records by their id; and the archive handler, which
keeps an archive year in the session. Records from before 2023 are visible only in a
session set to their archive year, and later ones only in the current period.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import parse_qs

import httpx2

from scraper.kinds import KINDS, RecordKind
from scraper.portal import ARCHIVE_HANDLER_URL
from tests.support.virtual_time import now

CURRENT_PERIOD_STARTS = date(2023, 1, 1)


@dataclass(frozen=True)
class Record:
    kind: str
    id: str
    day: date
    extra: tuple[tuple[str, object], ...] = ()

    def row(self) -> dict[str, Any]:
        published = datetime.combine(self.day, datetime.min.time()).isoformat()
        return {
            "Id": self.id,
            "EntityId": f"entity-{self.id}",
            "Date": published,
            **dict(self.extra),
        }


def records(kind: RecordKind, days: list[date], per_day: int, **extra: object) -> list[Record]:
    """`per_day` records of the kind on each of the days."""
    return [
        Record(kind.name, f"{kind.name}-{day.isoformat()}-{n}", day, tuple(extra.items()))
        for day in days
        for n in range(per_day)
    ]


@dataclass
class Seen:
    """A request the fake portal answered: what it was for, and when it started."""

    what: str  # "list <kind> <first>..<last> start=<n>", "detail <id>" or "archive <action>"
    at: float
    kind: str | None = None
    first: date | None = None
    last: date | None = None
    length: int = 0


@dataclass
class DatasetPortal:
    dataset: list[Record]
    latency: float = 0.05
    max_length: int | None = None  # Longer pages are cut short, as a portal limit would
    refuse: Callable[[Seen], httpx2.Response | None] = lambda seen: None
    seen: list[Seen] = field(default_factory=list)
    _sessions: dict[str, int] = field(default_factory=dict)

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(self.latency)
        cookie = request.headers.get("cookie", "")
        session = cookie.split("=", 1)[1] if cookie else ""
        headers: dict[str, str] = {}
        if not session:
            session = f"s{len(self._sessions)}"
            self._sessions[session] = 0
            headers["Set-Cookie"] = f"ASP.NET_SessionId={session}; path=/"
        url = str(request.url)
        if url.startswith(ARCHIVE_HANDLER_URL):
            return self._archive(request, session, headers)
        body = request.content.decode()
        if request.headers["content-type"].startswith("application/json"):
            return self._detail(json.loads(body), headers)
        return self._list(url, parse_qs(body), self._sessions[session], headers)

    def _answer(self, seen: Seen, headers: dict[str, str], body: object) -> httpx2.Response:
        self.seen.append(seen)
        refusal = self.refuse(seen)
        if refusal is not None:
            return refusal
        return httpx2.Response(200, headers=headers, json=body)

    def _archive(
        self, request: httpx2.Request, session: str, headers: dict[str, str]
    ) -> httpx2.Response:
        action = request.url.params["action"]
        self.seen.append(Seen(f"archive {action}", now()))
        if action == "set":
            self._sessions[session] = int(request.url.params["archiveYear"])
            return httpx2.Response(200, headers=headers, content=b"")
        return httpx2.Response(200, headers=headers, json=self._sessions[session])

    def _detail(self, body: dict[str, str], headers: dict[str, str]) -> httpx2.Response:
        [record_id] = body.values()
        return self._answer(
            Seen(f"detail {record_id}", now()), headers, {"Id": record_id, "Detail": True}
        )

    def _list(
        self, url: str, form: dict[str, list[str]], archive_year: int, headers: dict[str, str]
    ) -> httpx2.Response:
        model = json.loads(form["Discriminator"][0])
        kind = _kind(url, model)
        start, length = int(form["start"][0]), int(form["length"][0])
        first = _day(model.get("PeriodFrom", "")) or date.min
        last = _day(model.get("PeriodTo", "")) or date.max
        matching = sorted(
            (
                r
                for r in self.dataset
                if r.kind == kind.name
                and (first <= r.day <= last or not kind.dated)
                and _visible(r.day, archive_year)
            ),
            key=lambda r: (r.day, r.id),
            reverse=True,
        )
        shown = min(length, self.max_length or length)
        page = [r.row() for r in matching[start : start + shown]]
        seen = Seen(
            f"list {kind.name} {model.get('PeriodFrom', '')}..{model.get('PeriodTo', '')}"
            f" start={start}",
            now(),
            kind.name,
            first if kind.dated else None,
            last if kind.dated else None,
            length,
        )
        return self._answer(
            seen,
            headers,
            {
                "draw": 1,
                "data": page,
                "recordsTotal": len(matching),
                "recordsFiltered": len(matching),
            },
        )

    @property
    def details(self) -> list[str]:
        return [s.what.removeprefix("detail ") for s in self.seen if s.what.startswith("detail ")]

    @property
    def lists(self) -> list[Seen]:
        return [s for s in self.seen if s.what.startswith("list ")]


def _kind(url: str, model: dict[str, Any]) -> RecordKind:
    for kind in KINDS:
        if kind.list_url == url and kind.search_model(None).get(
            "ShowQuartalEvidenceContracts"
        ) == model.get("ShowQuartalEvidenceContracts"):
            return kind
    raise AssertionError(f"No list endpoint at {url}")


def _day(text: str) -> date | None:
    return datetime.strptime(text, "%d.%m.%Y").date() if text else None


def _visible(day: date, archive_year: int) -> bool:
    if archive_year:
        return day.year == archive_year
    return day >= CURRENT_PERIOD_STARTS
