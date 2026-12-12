"""Records copied from a backfill's snapshot log, one folder per set of cases.

tests/fixtures/copy_from_log.py copies them, masked, into tests/fixtures/e_nabavki/<set>/:
one file per case, and a `cases.json` that says what each case shows and which request
fetched it. A set of detail records keeps each record whole; a set of list rows keeps
the one row.
"""

import json
from typing import Any

from tests.support.portal import FIXTURES, Exchange


class CopiedCases:
    """One set of copied cases."""

    def __init__(self, folder: str) -> None:
        self._directory = FIXTURES / folder
        self._index = json.loads((self._directory / "cases.json").read_text(encoding="utf-8"))

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._index["cases"])

    @property
    def url(self) -> str:
        """The URL of the detail records, or of the list pages the rows were on."""
        url: str = self._index["url"]
        return url

    def request_body(self, name: str) -> str:
        """The request that fetched the case's record, or the list page its row was on."""
        body: str = self._index["cases"][name]["request_body"]
        return body

    def exchange(self, name: str) -> Exchange:
        """The case's detail record, under the request that fetched it."""
        return Exchange(self.url, self.request_body(name), self._content(name))

    def row(self, name: str) -> dict[str, Any]:
        """The case's list row."""
        row: dict[str, Any] = json.loads(self._content(name))
        return row

    def _content(self, name: str) -> bytes:
        return (self._directory / f"{name}.json").read_bytes()
