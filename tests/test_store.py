import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Barrier

import pytest

from hirejutsu import store as store_module
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match
from hirejutsu.store import MIGRATIONS, Store

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)


def make_job(external_id="1", **kwargs):
    fields = {
        "source": "greenhouse",
        "external_id": external_id,
        "title": "Backend Engineer",
        "company": "Acme",
        "url": f"https://boards.greenhouse.io/acme/jobs/{external_id}",
    }
    fields.update(kwargs)
    return Job(**fields)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_upsert_counts_new_jobs(store):
    assert store.upsert_jobs([make_job("1"), make_job("2")], NOW) == 2
    jobs = store.find_jobs()
    assert sorted(job.external_id for job in jobs) == ["1", "2"]
    assert all(job.id for job in jobs)


def test_upsert_updates_existing_job(store):
    store.upsert_jobs([make_job("1")], NOW)
    job_id = store.find_jobs()[0].id
    store.set_status(job_id, "applied", at=NOW)
    later = NOW + timedelta(days=1)
    assert store.upsert_jobs([make_job("1", title="Senior Backend Engineer")], later) == 0
    job = store.get_job(job_id)
    assert job.title == "Senior Backend Engineer"
    assert job.status == "applied"
    assert job.first_seen == NOW
    assert job.last_seen == later


@pytest.mark.parametrize("low, high", [
    (None, True), (False, 85_000), (float("nan"), 90_000), (10, float("inf")), ("unknown", 90_000),
    (120_000, 95_000), (None, 2**100),
])
def test_bad_pay_ranges_stay_unknown_after_storage(store, low, high):
    store.upsert_jobs([make_job(salary_min=low, salary_max=high, salary_period="year")], NOW)
    job = store.get_job(1)
    assert (job.salary_min, job.salary_max) == (None, None)


def test_job_fields_round_trip(store):
    posted = datetime(2026, 10, 15, 12, 30, tzinfo=timezone.utc)
    original = make_job(
        location="Remote, India",
        remote=True,
        description="Python and Django",
        posted_at=posted,
        salary_min=100000.0,
        salary_max=150000.0,
        salary_currency="USD",
        salary_period="year",
        employment_type="Full-time",
        department="Engineering",
        tags=["python", "django"],
    )
    store.upsert_jobs([original], NOW)
    job = store.find_jobs()[0]
    for name in ("location", "remote", "description", "posted_at", "salary_min", "salary_max",
                 "salary_currency", "salary_period", "employment_type", "department", "tags"):
        assert getattr(job, name) == getattr(original, name), name


def test_remote_unknown_stays_none(store):
    store.upsert_jobs([make_job(remote=None)], NOW)
    assert store.find_jobs()[0].remote is None


def test_find_jobs_filters(store):
    store.upsert_jobs([make_job("old")], NOW - timedelta(days=10))
    store.upsert_jobs([make_job("new"), make_job("done")], NOW)
    done = next(job for job in store.find_jobs() if job.external_id == "done")
    store.set_status(done.id, "skipped")
    recent = store.find_jobs(statuses=["new"], seen_since=NOW - timedelta(days=1))
    assert [job.external_id for job in recent] == ["new"]


def test_set_status_rejects_unknown_status(store):
    store.upsert_jobs([make_job()], NOW)
    with pytest.raises(HirejutsuError):
        store.set_status(store.find_jobs()[0].id, "maybe")


def test_set_status_rejects_unknown_job(store):
    with pytest.raises(HirejutsuError):
        store.set_status(999, "applied")


def test_set_status_keeps_note(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    store.set_status(job_id, "applied", note="referred by Sam")
    assert store.get_job(job_id).note == "referred by Sam"


def test_set_status_remembers_when(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    assert store.get_job(job_id).status_at is None
    store.set_status(job_id, "saved", at=NOW)
    assert store.get_job(job_id).status_at == NOW


def test_set_status_records_history(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    store.set_status(job_id, "applied", note="referred by Sam", at=NOW)
    store.set_status(job_id, "interview", at=NOW + timedelta(days=3))
    assert store.history(job_id) == [
        ("applied", NOW, "referred by Sam"),
        ("interview", NOW + timedelta(days=3), ""),
    ]


def test_add_note_keeps_status(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    store.set_status(job_id, "applied", at=NOW)
    store.add_note(job_id, "recruiter called", at=NOW + timedelta(hours=2))
    job = store.get_job(job_id)
    assert (job.status, job.note) == ("applied", "recruiter called")
    assert store.history(job_id)[-1] == (None, NOW + timedelta(hours=2), "recruiter called")


def test_add_note_rejects_unknown_job(store):
    with pytest.raises(HirejutsuError):
        store.add_note(999, "hello")


def test_upgrade_turns_existing_status_into_history(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", store_module.MIGRATIONS[:1])
    with Store(path) as old:
        old.upsert_jobs([make_job()], NOW)
        with old.conn:
            old.conn.execute("UPDATE jobs SET status = 'applied', status_at = ?, note = 'by email'", (NOW.isoformat(),))
    monkeypatch.undo()
    with Store(path) as store:
        job_id = store.find_jobs()[0].id
        assert store.history(job_id) == [("applied", NOW, "by email")]
        [legacy] = store.receipts(job_id)
        assert (legacy["at"], legacy["confirmed"], legacy["attachments"], legacy["url"]) == (NOW, False, {}, None)


def test_status_counts(store):
    store.upsert_jobs([make_job("1"), make_job("2"), make_job("3")], NOW)
    first, second, _ = store.find_jobs()
    store.set_status(first.id, "applied")
    store.set_status(second.id, "applied")
    assert store.status_counts() == {"new": 1, "applied": 2}


def test_applications_count_each_job_applied_to_once(store):
    store.upsert_jobs([make_job(name, company=name) for name in ("a", "b", "c", "d")], NOW)
    ids = {job.external_id: job.id for job in store.find_jobs()}
    store.set_status(ids["a"], "saved", at=NOW - timedelta(days=9))
    store.set_status(ids["a"], "applied", at=NOW - timedelta(days=8))
    store.set_status(ids["a"], "interview", at=NOW - timedelta(days=2))
    store.set_status(ids["a"], "rejected", at=NOW - timedelta(days=1))
    store.set_status(ids["b"], "applied", at=NOW - timedelta(days=3))
    store.set_status(ids["c"], "applied", at=NOW - timedelta(days=4))
    store.set_status(ids["c"], "new", at=NOW - timedelta(days=4))
    store.set_status(ids["d"], "skipped", at=NOW)
    assert sorted(store.applications()) == [
        ("a", NOW - timedelta(days=8), True),
        ("b", NOW - timedelta(days=3), False),
    ]


def test_pick_count(store):
    store.upsert_jobs([make_job("1"), make_job("2")], NOW)
    first, second = store.find_jobs()
    store.record_picks(date(2026, 10, 16), [Match(first, 0.5)])
    store.record_picks(date(2026, 10, 17), [Match(second, 0.4)])
    assert store.pick_count() == 2


def test_picks_round_trip(store):
    store.upsert_jobs([make_job("1"), make_job("2")], NOW)
    first, second = sorted(store.find_jobs(), key=lambda job: job.external_id)
    day = date(2026, 10, 17)
    store.record_picks(day, [Match(second, 0.9, ["python"]), Match(first, 0.5, [])])
    picks = store.picks(day)
    assert [(match.job.id, match.score, match.reasons) for match in picks] == [
        (second.id, 0.9, ["python"]),
        (first.id, 0.5, []),
    ]
    assert store.picked_job_ids() == {first.id, second.id}
    assert store.picked_job_ids(before=day) == set()


def test_record_picks_adds_to_same_day(store):
    store.upsert_jobs([make_job("1"), make_job("2")], NOW)
    first, second = store.find_jobs()
    day = date(2026, 10, 17)
    store.record_picks(day, [Match(first, 0.5)])
    store.record_picks(day, [Match(second, 0.7)])
    assert [match.job.id for match in store.picks(day)] == [first.id, second.id]


def test_concurrent_runs_only_return_their_own_picks(tmp_path):
    path = tmp_path / "test.db"
    with Store(path) as store:
        store.upsert_jobs([make_job(str(i), company=f"Company {i}") for i in range(3)], NOW)
    ready = Barrier(2, timeout=10)

    def rank(index):
        with Store(path) as store:
            jobs = store.find_jobs()
            matches = [Match(jobs[0], 1), Match(jobs[index], 0.5)]
            ready.wait()
            saved = store.record_picks(NOW.date(), matches, alert_at=NOW if index == 1 else None)
            return [match.job.id for match in saved]

    with ThreadPoolExecutor(max_workers=2) as pool:
        watch, daily = list(pool.map(rank, (1, 2)))
    with Store(path) as store:
        assert sorted(watch + daily) == [1, 2, 3]
        assert store.alerted_job_ids() == set(watch)
        assert [row[0] for row in store.conn.execute("SELECT rank FROM picks ORDER BY rank")] == [1, 2, 3]


def test_concurrent_runs_cannot_pick_two_rows_for_one_vacancy(tmp_path):
    path = tmp_path / "test.db"
    link = "https://jobs.lever.co/acme/a1"
    with Store(path) as start:
        start.upsert_jobs([make_job("a", source="linkedin", url=link + "?ref=board"),
                           make_job("b", source="lever", url=link + "/apply")], NOW)
    ready = Barrier(2, timeout=10)

    def pick(number):
        with Store(path) as store:
            match = Match(store.get_job(number), 0.7)
            ready.wait()
            return store.record_picks(NOW.date(), [match])

    with ThreadPoolExecutor(max_workers=2) as pool:
        batches = list(pool.map(pick, (1, 2)))
    assert sorted(map(len, batches)) == [0, 1]
    with Store(path) as store:
        assert store.pick_count() == 1


def test_log_fetch(store):
    store.log_fetch("lever", NOW, 1.5, found=10, added=3)
    store.log_fetch("ashby", NOW, 0.2, found=0, added=0, error="timeout")
    rows = store.last_fetches()
    assert {row["source"]: row["error"] for row in rows} == {"lever": "", "ashby": "timeout"}


def test_old_fetch_notes_do_not_trigger_automatic_retries(tmp_path):
    path = tmp_path / "upgrade.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(MIGRATIONS[0])
        conn.execute("PRAGMA user_version = 1")
        conn.execute(
            "INSERT INTO fetches (source, started_at, seconds, found, added, error) VALUES (?, ?, ?, ?, ?, ?)",
            ("demo", NOW.isoformat(), 1, 0, 0, "warning or error"),
        )
    conn.close()
    with Store(path) as store:
        assert store.last_fetches()[0]["outcome"] == "unknown"
        assert store.failed_sources() == []
        assert store.last_refresh() is None


def test_prune_drops_stale_untouched_jobs(store):
    store.upsert_jobs([make_job("stale"), make_job("kept"), make_job("picked")], NOW - timedelta(days=60))
    jobs = {job.external_id: job for job in store.find_jobs()}
    store.set_status(jobs["kept"].id, "applied")
    store.record_picks(date(2026, 8, 1), [Match(jobs["picked"], 0.5)])
    assert store.prune(NOW - timedelta(days=30)) == 1
    assert sorted(job.external_id for job in store.find_jobs()) == ["kept", "picked"]


def test_prune_keeps_history_of_jobs_set_back_to_new(store):
    store.upsert_jobs([make_job()], NOW - timedelta(days=60))
    job_id = store.find_jobs()[0].id
    store.set_status(job_id, "applied")
    store.set_status(job_id, "new")
    assert store.prune(NOW - timedelta(days=30)) == 0
    assert [status for status, _, _ in store.history(job_id)] == ["applied", "new"]


def test_reopening_keeps_data(tmp_path):
    path = tmp_path / "test.db"
    with Store(path) as store:
        store.upsert_jobs([make_job()], NOW)
    with Store(path) as store:
        assert len(store.find_jobs()) == 1


def test_ai_scores_are_kept_per_job_model_and_resume(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    store.save_ai_scores("model-a", "resume-1", {job_id: (8.0, "Good fit")})
    assert store.ai_score(job_id, "model-a", "resume-1") == (8.0, "Good fit")
    assert store.ai_score(job_id, "model-b", "resume-1") is None
    assert store.ai_score(job_id, "model-a", "resume-2") is None


def test_save_ai_scores_replaces_an_older_score(store):
    store.upsert_jobs([make_job()], NOW)
    job_id = store.find_jobs()[0].id
    store.save_ai_scores("m", "r", {job_id: (3.0, "Old")})
    store.save_ai_scores("m", "r", {job_id: (6.0, "New")})
    assert store.ai_score(job_id, "m", "r") == (6.0, "New")


def test_prune_also_drops_ai_scores(store):
    store.upsert_jobs([make_job("stale")], NOW - timedelta(days=60))
    job_id = store.find_jobs()[0].id
    store.save_ai_scores("m", "r", {job_id: (5.0, "")})
    assert store.prune(NOW - timedelta(days=30)) == 1
    assert store.ai_score(job_id, "m", "r") is None


def test_older_database_gets_the_ai_scores_table(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[0])
    conn.execute("PRAGMA user_version = 1")
    conn.close()
    with Store(path) as store:
        assert store.ai_score(1, "m", "r") is None


def test_cached_ai_replies_expire_and_follow_their_job(store):
    store.upsert_jobs([make_job("stale")], NOW - timedelta(days=60))
    job_id = store.find_jobs()[0].id
    store.save_ai_reply(job_id, "email", "key", "Draft")
    assert store.ai_reply(job_id, "email", "key") == "Draft"
    with store.conn:
        store.conn.execute("UPDATE ai_replies SET created_at = datetime('now', '-8 days')")
    assert store.ai_reply(job_id, "email", "key") is None
    store.save_ai_reply(job_id, "explain", "key2", "Verdict")
    assert store.conn.execute("SELECT COUNT(*) FROM ai_replies").fetchone()[0] == 1
    assert store.prune(NOW - timedelta(days=30)) == 1
    assert store.conn.execute("SELECT COUNT(*) FROM ai_replies").fetchone()[0] == 0
