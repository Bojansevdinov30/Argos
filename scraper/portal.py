"""The e-nabavki portal client: its request shapes, its paging and the politeness rules.

Interface: `PortalClient.notices(window)` yields the raw responses for the notices
(Tenders) published in a date window: every page of the notices list, then each
notice's detail record. Everything it yields goes unchanged into the snapshot log.

Politeness, decided on 11 December 2026 for the demo deadline (it supersedes the
spec's "at most 1 request per 2 s"):
- One connection, under a configurable rate ceiling.
- A generic client name. Nothing sent identifies a person.
- It stops, without retrying, on a Cloudflare challenge, a 403 or a 429. It also
  stops after repeated errors: three in a row, or ten in all, successes between them
  or not. It never tries to get around a block: no proxies, no IP rotation.
"""

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Self
from urllib.parse import urlencode

import httpx2

SOURCE = "e-nabavki"
BASE_URL = "https://e-nabavki.gov.mk/"
NOTICES_LIST_URL = f"{BASE_URL}Services/Notices.asmx/GetGridData"
NOTICE_DETAIL_URL = f"{BASE_URL}Dossie/GetDossieForEntity"

USER_AGENT = "Argos/0.1 (public procurement research)"
DEFAULT_MAX_RATE = 5.0  # requests per second
DEFAULT_PAGE_LENGTH = 100  # notices per list page; the largest the portal accepts is untested
MAX_ATTEMPTS = 3  # tries per request when the portal fails with a 5xx or the network fails
MAX_ERRORS = 10  # errors per client, in all, before it stops even though some requests succeed
TIMEOUT = 30.0  # seconds

# The notices list's columns, in the order the portal's own grid sends them. Its
# DataTables paging names them, and sorts by column 5, the announcement date.
_NOTICE_COLUMNS = (
    "ProcessNumber",
    "ContractingInstitutionName",
    "Subject",
    "GoodsWorksServices",
    "EntityProcedureType",
    "AnnouncementDate",
    "FinalDay",
    "Documents",
)
_SORT_COLUMN = 5
# Markers of a Cloudflare challenge page, for when the cf-mitigated header is missing.
_CHALLENGE_MARKERS = (b"challenge-platform", b"cf-chl", b"Just a moment")


@dataclass(frozen=True)
class DateWindow:
    """A range of days, both ends included."""

    first: date
    last: date

    def __post_init__(self) -> None:
        if self.first > self.last:
            raise ValueError(f"The window starts ({self.first}) after it ends ({self.last}).")


@dataclass(frozen=True)
class RawResponse:
    """One response from a public source, exactly as it arrived."""

    source: str
    url: str
    request_body: str
    fetched_at: datetime
    content: bytes


class PortalStopped(Exception):
    """The client stopped fetching: the portal objected, or kept failing."""

    def __init__(self, url: str, reason: str) -> None:
        super().__init__(f"Stopped at {url}: {reason}.")
        self.url = url
        self.reason = reason


class PortalClient:
    """Fetches raw responses from e-nabavki, one request at a time, under a rate ceiling.

    `transport`, `clock` and `sleep` are there for tests, which replay recorded
    responses and never reach the live site.
    """

    def __init__(
        self,
        *,
        max_rate: float = DEFAULT_MAX_RATE,
        page_length: int = DEFAULT_PAGE_LENGTH,
        transport: httpx2.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_rate <= 0:
            raise ValueError("The rate ceiling must be above 0 requests per second.")
        if page_length < 1:
            raise ValueError("A list page must hold at least one notice.")
        self._min_interval = 1 / max_rate
        self._page_length = page_length
        self._clock = clock
        self._sleep = sleep
        self._last_request: float | None = None
        self._errors = 0  # 5xx answers and network failures so far
        self._http = httpx2.Client(
            transport=transport,
            headers={"User-Agent": USER_AGENT, "X-Requested-With": "XMLHttpRequest"},
            timeout=TIMEOUT,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def notices(self, window: DateWindow) -> Iterator[RawResponse]:
        """The notices published in the window: each list page, then each notice's detail."""
        entity_ids: dict[str, None] = {}  # In list order, without repeats.
        start = 0
        while True:
            page = self._post(
                NOTICES_LIST_URL,
                _notices_list_form(window, start, self._page_length),
                "application/x-www-form-urlencoded; charset=UTF-8",
            )
            yield page
            rows, total = _list_rows(page)
            entity_ids.update((str(row["Id"]), None) for row in rows)
            start += self._page_length
            if not rows or start >= total:
                break
        for entity_id in entity_ids:
            yield self.notice(entity_id)

    def notice(self, entity_id: str) -> RawResponse:
        """One notice's detail record, by the portal's id for it."""
        return self._post(
            NOTICE_DETAIL_URL,
            _compact_json({"entityId": entity_id}),
            "application/json; charset=UTF-8",
        )

    def _post(self, url: str, body: str, content_type: str) -> RawResponse:
        failures: list[str] = []
        while True:
            self._wait_for_turn()
            fetched_at = datetime.now(UTC)
            try:
                response = self._http.post(
                    url, content=body.encode(), headers={"Content-Type": content_type}
                )
            except httpx2.TransportError as error:
                failures.append(type(error).__name__)
            else:
                if (refusal := _refusal(response)) is not None:
                    raise PortalStopped(url, f"{refusal}; not retried")
                if response.status_code < 500:
                    _check_success(url, response)
                    return RawResponse(SOURCE, url, body, fetched_at, response.content)
                failures.append(f"HTTP {response.status_code}")
            self._errors += 1
            if self._errors >= MAX_ERRORS:
                raise PortalStopped(
                    url, f"{self._errors} errors since it started, the last {failures[-1]}"
                )
            if len(failures) >= MAX_ATTEMPTS:
                raise PortalStopped(url, f"{len(failures)} errors in a row ({', '.join(failures)})")
            self._sleep(2.0 ** len(failures))  # Back off before trying again.

    def _wait_for_turn(self) -> None:
        """Keep requests at least 1/max_rate seconds apart."""
        if self._last_request is not None:
            wait = self._last_request + self._min_interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()


def notice_page(entity_id: str, procedure_type_id: int | None) -> str:
    """The notice's page on the portal, as the portal's own notices grid links to it."""
    procedure_type = f"/{procedure_type_id}" if procedure_type_id is not None else ""
    return f"{BASE_URL}PublicAccess/home.aspx#/dossie/{entity_id}{procedure_type}"


def _refusal(response: httpx2.Response) -> str | None:
    """Why the portal refused us, if it did: a challenge, a block or a rate limit."""
    if response.headers.get("cf-mitigated", "").lower() == "challenge" or (
        "html" in response.headers.get("content-type", "")
        and any(marker in response.content for marker in _CHALLENGE_MARKERS)
    ):
        return "a Cloudflare challenge"
    if response.status_code == 403:
        return "HTTP 403, access refused"
    if response.status_code == 429:
        return "HTTP 429, too many requests"
    return None


def _check_success(url: str, response: httpx2.Response) -> None:
    """Stop on anything but a JSON 200: an unexpected answer is no time to keep going."""
    if response.status_code != 200:
        raise PortalStopped(url, f"unexpected HTTP {response.status_code}; not retried")
    try:
        json.loads(response.content)
    except ValueError:
        raise PortalStopped(url, "the response was not JSON; not retried") from None


def _list_rows(page: RawResponse) -> tuple[list[dict[str, Any]], int]:
    body = json.loads(page.content)
    try:
        rows, total = body["data"], int(body["recordsFiltered"])
        if not all(isinstance(row, dict) and row.get("Id") for row in rows):
            raise TypeError("a row without an Id")
    except (KeyError, TypeError, ValueError):
        raise PortalStopped(page.url, "the notices list did not have its usual shape") from None
    return rows, total


def _notices_list_form(window: DateWindow, start: int, length: int) -> str:
    """The form the portal's notices grid posts: DataTables 1.10 paging plus the search model.

    The search model's field names come from `models.NoticesSearchModel` in the
    portal's js/app/models.js. An empty Status means every status.
    """
    fields: list[tuple[str, str]] = [("draw", "1")]
    for index, column in enumerate(_NOTICE_COLUMNS):
        fields += [
            (f"columns[{index}][data]", column),
            (f"columns[{index}][name]", ""),
            (f"columns[{index}][searchable]", "true"),
            (f"columns[{index}][orderable]", "true"),
            (f"columns[{index}][search][value]", ""),
            (f"columns[{index}][search][regex]", "false"),
        ]
    fields += [
        ("order[0][column]", str(_SORT_COLUMN)),
        ("order[0][dir]", "desc"),
        ("start", str(start)),
        ("length", str(length)),
        ("search[value]", ""),
        ("search[regex]", "false"),
        ("Discriminator", _compact_json(_notices_search_model(window))),
    ]
    return urlencode(fields)


def _notices_search_model(window: DateWindow) -> dict[str, object]:
    return {
        "ContractingInstitution": "",
        "EauctionOnly": False,
        "TypeOfPublicContract": "",
        "Status": "",
        "OngoingComplitedStatus": "",
        "TypeOfProcedure": 0,
        "ProcessNumber": "",
        "IsSmallPublicProcurement": False,
        "EprocurementOnly": False,
        "PrivatePartnershipOnly": False,
        "ContractingInstitutionName": "",
        "Subject": "",
        "PeriodFrom": window.first.strftime("%d.%m.%Y"),
        "PeriodTo": window.last.strftime("%d.%m.%Y"),
        "SmallOnly": False,
        "BigOnly": False,
        "LotSubject": "",
        "OfferType": "",
    }


def _compact_json(value: object) -> str:
    """JSON the way the portal's own scripts send it (JSON.stringify): no spaces."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
