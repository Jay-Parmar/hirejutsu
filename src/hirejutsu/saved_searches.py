"""Local alerts for postings discovered since the last review."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

from .errors import HirejutsuError
from .store import Store

MAX_SEARCHES = 24


@dataclass(frozen=True)
class SavedSearch:
    id: int
    name: str
    query: str
    status: str
    age: str
    remote_only: bool
    open_only: bool
    seen: int

    def filters(self) -> dict:
        return dict(query=self.query, status=self.status, age=self.age, remote_only=self.remote_only,
                    open_only=self.open_only, since_id=self.seen)


def find(store: Store, number: int) -> SavedSearch | None:
    row = store.conn.execute("SELECT * FROM saved_searches WHERE id = ?", (number,)).fetchone()
    return SavedSearch(**row) if row else None


def create(store: Store, name: str, *, query: str, status: str, age: str, remote_only: bool, open_only: bool) -> int:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 60:
        raise HirejutsuError("Give this search a name of up to 60 characters.")
    with store._write():
        names = [row[0].casefold() for row in store.conn.execute("SELECT name FROM saved_searches")]
        if name.casefold() in names:
            raise HirejutsuError("Choose a different name for this search.")
        if len(names) >= MAX_SEARCHES:
            raise HirejutsuError(f"Remove a search before saving more than {MAX_SEARCHES}.")
        result = store.conn.execute(
            "INSERT INTO saved_searches (name, query, status, age, remote_only, open_only, seen) "
            "SELECT ?, ?, ?, ?, ?, ?, COALESCE(MAX(id), 0) FROM jobs",
            (name, query, status, age, remote_only, open_only),
        )
        return result.lastrowid


def saved(store: Store) -> Iterator[SavedSearch]:
    rows = store.conn.execute("SELECT * FROM saved_searches ORDER BY name COLLATE NOCASE").fetchall()
    return (SavedSearch(**row) for row in rows)


def summaries(store: Store, now: datetime | None = None) -> Iterator[tuple[SavedSearch, int, int]]:
    """Keep each count paired with the highest matching ID the user saw."""
    now = now or datetime.now(timezone.utc)
    for search in saved(store):
        count, through = store.match_summary(**search.filters(), now=now)
        yield search, count, through


def unread(store: Store) -> dict[int, int]:
    return {search.id: count for search, count, _ in summaries(store) if count}


def mark_seen(store: Store, number: int, through: int) -> None:
    with store._write():
        result = store.conn.execute(
            "UPDATE saved_searches SET seen = MAX(seen, ?) WHERE id = ? AND ? <= (SELECT MAX(id) FROM jobs)",
            (through, number, through),
        )
        if not result.rowcount:
            raise HirejutsuError("Refresh the saved searches and try again.")


def remove(store: Store, number: int) -> None:
    with store._write():
        store.conn.execute("DELETE FROM saved_searches WHERE id = ?", (number,))
