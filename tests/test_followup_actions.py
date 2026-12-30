"""Per-recipient actions on saved job history."""

import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import store as storage
from hirejutsu.models import Job
from hirejutsu.store import Store

START = datetime(2026, 11, 2, 10, tzinfo=timezone.utc)
NOW = START + timedelta(days=12)
SENT = "Emailed one@example.org, two@example.org"


def seed(store):
    store.upsert_jobs([Job("lever", str(i), f"Role {i}", "Acme", f"https://example.org/{i}") for i in (1, 2)], START)
    store.set_status(1, "applied", at=START)
    store.add_note(1, SENT, at=START)
    store.add_note(1, "Asked Ravi for a referral", at=START)
    store.set_status(2, "applied", at=START)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "jobs.db") as store:
        seed(store)
        yield store


def test_migrate_old_notes_without_guessing_recipient_actions(tmp_path, monkeypatch):
    index = next(i for i, migration in enumerate(storage.MIGRATIONS) if "CREATE TABLE followup_actions" in migration)
    path = tmp_path / "jobs.db"
    with monkeypatch.context() as old:
        old.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:index])
        with Store(path) as store:
            seed(store)
            store.add_note(1, "Followed up", at=NOW)
            before = store.histories()
    with Store(path) as store:
        assert store.histories() == before
        assert all(event.action is None for event in store.followup_events(1)[1])


def test_link_action_to_original_recipient_without_rewriting_the_history(store):
    origin = store.followup_events(1)[1][1]
    until = date(2026, 12, 3)
    store.add_followup_note(1, "Snoozed two@example.org", NOW, origin.id, 1, "snooze", until)
    assert store.history(1)[-1] == (None, NOW, "Snoozed two@example.org")
    [last] = store.followup_events(1).values()
    assert last[-1][4:] == (origin.id, 1, "snooze", until)
    assert store.history(1)[1][2] == SENT
    assert store.get_job(1).status == "applied"


def test_action_and_note_roll_back_together(store):
    before = store.histories()
    with pytest.raises(sqlite3.IntegrityError):
        store.add_followup_note(1, "Snoozed two@example.org", NOW, 999, 1, "snooze", NOW.date())
    assert store.histories() == before
    assert store.get_job(1).note == before[1][-1][2]
