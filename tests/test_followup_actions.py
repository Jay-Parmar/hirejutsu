"""Per-recipient actions on saved job history."""

import sqlite3
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import store as storage
from hirejutsu.errors import HirejutsuError
from hirejutsu.followups import FOLLOWUPS_DEFAULTS as SETTINGS
from hirejutsu.followups import for_job, pending_followups, record_action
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


def steps(store):
    return for_job(store, 1, SETTINGS)


def due(store, now=NOW):
    rows, quiet = pending_followups(store, SETTINGS, now.astimezone().date())
    assert 1 not in quiet
    return [item.who for job_id, items, _ in rows if job_id == 1 for item in items]


def test_separate_reminders_for_each_address_referral_and_application(store):
    applied, first, second, referral = steps(store)
    assert len({item.key for item in steps(store)}) == 4
    assert due(store) == ["", "one@example.org", "two@example.org", "Ravi"]
    assert record_action(store, 1, SETTINGS, "done", first.key, NOW) == "Followed up with one@example.org"
    assert due(store) == ["", "two@example.org", "Ravi"]
    assert record_action(store, 1, SETTINGS, "reply", referral.key, NOW) == "Reply from Ravi"
    assert due(store) == ["", "two@example.org"]
    assert record_action(store, 1, SETTINGS, "done", applied.key, NOW) == "Followed up"
    assert due(store) == ["two@example.org"]
    assert [item.key for item in steps(store) if item.waiting] == [second.key]
    assert due(store, NOW + timedelta(days=40)) == ["two@example.org"]
    assert store.get_job(1).status == "applied"


def test_replay_old_notes_without_reinterpreting_them_as_targeted_actions(store):
    store.add_note(1, "Followed up", at=NOW)
    assert due(store) == []
    assert all(item.done == NOW for item in steps(store))


def test_duplicate_address_in_one_email_has_only_one_reminder(store):
    store.add_note(2, "Emailed one@example.org, ONE@example.org, , two@example.org", START)
    assert [item.who for item in for_job(store, 2, SETTINGS)] == ["", "one@example.org", "two@example.org"]


def test_repeated_contact_at_the_same_time_has_its_own_identity(store):
    store.add_note(1, SENT, START)
    record_action(store, 1, SETTINGS, "reply", steps(store)[-1].key, NOW)
    assert due(store) == ["", "one@example.org", "two@example.org", "Ravi", "one@example.org"]


def test_snooze_survives_no_reply_cutoff_and_wakes_on_the_selected_local_day(store):
    at = NOW + timedelta(days=60)
    until = at.astimezone().date().isoformat()
    key = steps(store)[1].key
    assert record_action(store, 1, SETTINGS, "snooze", key, NOW, until) == f"Snoozed one@example.org until {until}"
    assert due(store, at - timedelta(days=1)) == ["", "two@example.org", "Ravi"]
    assert due(store, at) == ["", "one@example.org", "two@example.org", "Ravi"]
    with pytest.raises(HirejutsuError, match="changed"):
        record_action(store, 1, SETTINGS, "done", key, at)
    record_action(store, 1, SETTINGS, "done", steps(store)[1].key, at)
    assert due(store, at) == ["", "two@example.org", "Ravi"]


@pytest.mark.parametrize("until", ["", "2026-02-30", "2026-11-14", "20261210", "tomorrow"])
def test_invalid_snooze_leaves_history_unchanged(store, until):
    before = store.histories()
    with pytest.raises(HirejutsuError, match="date"):
        record_action(store, 1, SETTINGS, "snooze", steps(store)[1].key, NOW, until)
    assert store.histories() == before


def test_reply_after_nudge_closes_one_contact_and_keeps_original_note(store):
    key = steps(store)[1].key
    record_action(store, 1, SETTINGS, "done", key, NOW)
    with pytest.raises(HirejutsuError, match="changed"):
        record_action(store, 1, SETTINGS, "reply", key, NOW)
    new = steps(store)[1]
    record_action(store, 1, SETTINGS, "reply", new.key, NOW)
    assert [note for _, _, note in store.history(1)][-2:] == [
        "Followed up with one@example.org", "Reply from one@example.org",
    ]
    assert due(store, NOW + timedelta(days=90)) == ["", "two@example.org", "Ravi"]


def test_late_reply_after_no_reply_note_never_reopens_old_drafts(store):
    key = steps(store)[1].key
    when = NOW + timedelta(days=25)
    store.add_note(1, "No reply after 21 days", when)
    later = steps(store)[1]
    assert later.quiet == when and later.key != key
    with pytest.raises(HirejutsuError, match="changed"):
        record_action(store, 1, SETTINGS, "done", later.key, when)
    record_action(store, 1, SETTINGS, "reply", later.key, when)
    assert due(store, when) == []
    assert [item.who for item in steps(store)] == ["", "two@example.org", "Ravi"]
    assert [note for _, _, note in store.history(1)][-2:] == [
        "No reply after 21 days", "Reply from one@example.org",
    ]


def test_reject_ambiguous_replayed_wrong_job_and_old_attempt_actions(store):
    key = steps(store)[0].key
    before = store.histories()
    with pytest.raises(HirejutsuError, match="Choose one"):
        record_action(store, 1, SETTINGS, "done", None, NOW)
    with pytest.raises(HirejutsuError, match="changed"):
        record_action(store, 2, SETTINGS, "reply", key, NOW)
    assert store.histories() == before
    store.set_status(1, "rejected", at=NOW)
    store.set_status(1, "applied", at=NOW)
    with pytest.raises(HirejutsuError, match="changed"):
        record_action(store, 1, SETTINGS, "done", key, NOW)
    assert len(steps(store)) == 1
    assert steps(store)[0].waiting
    with pytest.raises(HirejutsuError, match="Choose one"):
        record_action(store, 1, SETTINGS, "done", None, NOW)


def test_legacy_done_cannot_fall_through_to_an_application_after_the_contacts_reply(store):
    for item in steps(store)[1:]:
        record_action(store, 1, SETTINGS, "reply", item.key, NOW)
    assert len(steps(store)) == 1
    with pytest.raises(HirejutsuError, match="Choose one"):
        record_action(store, 1, SETTINGS, "done", None, NOW)
    assert steps(store)[0].waiting
