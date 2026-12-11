"""The local snapshot store: snapshot contents kept on the machine that fetched them.

When the database reaches its size budget (Supabase's free plan holds 500 MB), the
backfill keeps each new response's body here instead. The database keeps the rest of
the entry: source, URL, request body, fetched time, content hash and chain hashes
(ADR-0005). So the chain still proves what was fetched, and every body read from here
is checked against the content hash it records.

Bodies are stored gzip-compressed, one file per content hash, so a body is stored
once however often it is fetched. The store lives in the directory ARGOS_LOCAL_SNAPSHOTS
names, or else in data/snapshots in the repo, which git ignores. The directory is only
created when the first body is kept there.
"""

import gzip
import os
from pathlib import Path

from db import REPO_ROOT, load_env

ENV = "ARGOS_LOCAL_SNAPSHOTS"
DEFAULT_ROOT = REPO_ROOT / "data" / "snapshots"


class LocalStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    @classmethod
    def from_env(cls) -> "LocalStore":
        """The store ARGOS_LOCAL_SNAPSHOTS names, in the environment or `.env`, or the default."""
        load_env()
        return cls(Path(os.environ.get(ENV, "").strip() or DEFAULT_ROOT))

    def put(self, content_hash: str, content: bytes) -> None:
        """Keep the body under its hash, durably, before the database records the entry."""
        path = self._path(content_hash)
        if self.get(content_hash) == content:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        with temporary.open("wb") as file:
            file.write(gzip.compress(content))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)

    def get(self, content_hash: str) -> bytes | None:
        """The body kept under the hash, or None when this machine doesn't have it.

        A file whose body no longer matches its hash is returned as it is: checking it
        is the reader's job, so that the chain check can name the entry."""
        try:
            return gzip.decompress(self._path(content_hash).read_bytes())
        except (FileNotFoundError, gzip.BadGzipFile, EOFError):
            return None

    def __str__(self) -> str:
        return str(self.root)

    def _path(self, content_hash: str) -> Path:
        if len(content_hash) != 64 or not all(c in "0123456789abcdef" for c in content_hash):
            raise ValueError(f"Not a SHA-256 hash in hex: {content_hash!r}")
        return self.root / content_hash[:2] / f"{content_hash}.gz"
