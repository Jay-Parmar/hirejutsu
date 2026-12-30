"""Interview scheduling across attempts."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.errors import HirejutsuError
from hirejutsu.interviews import cancel, schedule, upcoming
from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime.now(timezone.utc)
FIRST = (NOW + timedelta(days=1)).replace(second=0, microsecond=0)
SECOND = FIRST + timedelta(hours=1)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("test", str(i), f"Role {i}", "Acme", f"https://example.org/{i}")
                           for i in [1, 2]], NOW)
        store.set_status(1, "applied")
        yield store


def test_multiple_rounds_mark_interview_once_and_sort_by_start(store):
    late = schedule(store, 1, "Panel", SECOND)
    early = schedule(store, 1, "  Phone  screen ", FIRST.astimezone(timezone(timedelta(hours=4))), "Ask about team")
    assert [status for status, _, _ in store.history(1)] == ["applied", "interview", None]
    assert len(store.receipts(1)) == 1
    assert [item["id"] for item in upcoming(store)] == [early, late]
    assert upcoming(store)[0] == {"id": early, "job_id": 1, "company": "Acme", "title": "Role 1",
                                  "round": "Phone screen", "note": "Ask about team",
                                  "starts_at": FIRST.astimezone().isoformat()}
    assert upcoming(store, job_id=2) == []
    assert [item["id"] for item in upcoming(store, now=SECOND)] == [late]
    assert not upcoming(store, now=SECOND + timedelta(seconds=1))


def test_cancellation_and_replacement_are_scoped_and_atomic(store):
    first = schedule(store, 1, "Coding", FIRST)
    second = schedule(store, 1, "Design", SECOND)
    with pytest.raises(HirejutsuError, match="no longer"):
        cancel(store, 2, first)
    with pytest.raises(HirejutsuError, match="already"):
        schedule(store, 1, "Conflict", SECOND, replaces=first)
    assert [item["id"] for item in upcoming(store)] == [first, second]
    assert len(store.history(1)) == 3
    moved = schedule(store, 1, "Pairing", FIRST + timedelta(days=1), replaces=first)
    cancel(store, 1, second)
    assert [item["id"] for item in upcoming(store)] == [moved]
    assert "Cancelled Coding" in store.history(1)[3][2]
    with pytest.raises(HirejutsuError):
        cancel(store, 1, first)


@pytest.mark.parametrize("status", ["saved", "skipped", "new", "offer", "rejected", "applied"])
def test_ended_attempt_cannot_reactivate_old_interviews(store, status):
    schedule(store, 1, "Round one", FIRST)
    store.set_status(1, status, at=NOW - timedelta(days=5))
    assert not upcoming(store)
    store.set_status(1, "interview")
    assert not upcoming(store)
    assert "Round one" in store.history(1)[1][2]


def test_invalid_requests_leave_the_job_unchanged(store):
    with pytest.raises(HirejutsuError):
        schedule(store, 2, "Screening", FIRST)
    for name, when in [(" ", FIRST), ("Phone", FIRST.replace(tzinfo=None)), ("Phone", NOW), ("a" * 101, FIRST)]:
        with pytest.raises(HirejutsuError):
            schedule(store, 1, name, when)
    assert store.get_job(1).status == "applied"
    assert not upcoming(store)
