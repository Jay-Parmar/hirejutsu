"""The same hosted vacancy can arrive from a board, a feed and the company itself."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

from hirejutsu import applications
from hirejutsu.alerts import pick_alerts
from hirejutsu.app import App
from hirejutsu.config import Config
from hirejutsu.daily import candidates, pick_today
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store
from test_applications_command import home, run


NOW = datetime(2026, 12, 29, 9, tzinfo=timezone.utc)
YESTERDAY = NOW - timedelta(days=1)
URL = "https://jobs.lever.co/acme/backend"
PROFILE = Profile(skills=["python"])


def alias():
    return Job("linkedin", "other", "Python Engineer", "Acme", URL + "/apply?source=linkedin", description="Python")


@pytest.mark.parametrize("status", ["saved", "applied", "interview", "offer", "rejected", "skipped"])
def test_a_new_alias_of_a_tracked_posting_stays_out_of_picks_and_alerts(tmp_path, status):
    config = Config({}, tmp_path)
    with Store(config.db_path) as store:
        store.upsert_jobs([Job("lever", "backend", "Engineer", "Acme", URL)], YESTERDAY)
        store.set_status(1, status)
        store.upsert_jobs([alias()], NOW)
        assert candidates(store, NOW) == []
        assert pick_alerts(store, config, PROFILE, NOW, since=NOW) == []
        assert pick_today(store, config, PROFILE, NOW) == []


def test_aliases_of_an_earlier_pick_stay_out_of_new_picks(tmp_path):
    config = Config({}, tmp_path)
    with Store(config.db_path) as store:
        store.upsert_jobs([alias()], YESTERDAY)
        store.record_picks(YESTERDAY.date(), [Match(store.get_job(1), 0.8)])
        store.upsert_jobs([Job("lever", "backend", "Engineer", "Acme", URL, description="Python")], NOW)
        assert candidates(store, NOW) == []


def test_only_one_alias_can_have_an_open_plan(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
    assert run(home, capsys, "prepare", "1")[0] == 0
    assert run(home, capsys, "prepare", "4") == (
        1, {"job_id": 4, "status": "blocked", "reason": "duplicate_application"},
    )
    with Store(home / "hirejutsu.db") as store:
        assert store.application(4) is None


def test_filling_rechecks_status_on_other_boards(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == 0
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
        store.set_status(4, "applied")
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("opened browser"))
    for action in ("prepare", "fill"):
        assert run(home, capsys, action, "1") == (
            1, {"job_id": 1, "status": "blocked", "reason": "duplicate_application"},
        )


def test_concurrent_preparations_do_not_create_duplicate_plans(home, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias()], NOW)
    both = Barrier(2, timeout=10)
    original = applications.make_plan

    def synchronized(*args):
        plan = original(*args)
        both.wait()
        return plan

    def prepare(job_id):
        app = App(home)
        with app.store:
            try:
                return applications.prepare(app, job_id)["result"]["status"]
            except applications.ApplicationBlocked as exc:
                return exc.reason

    monkeypatch.setattr(applications, "make_plan", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(prepare, [1, 4])) == ["duplicate_application", "prepared"]
    with Store(home / "hirejutsu.db") as store:
        assert len(store.application_plans()) == 1


def test_a_receipt_protects_the_original_destination_when_a_source_link_changes(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
        changed = Job("lever", "backend", "Other", "Acme", "https://careers.example.org/acme/changed")
        store.upsert_jobs([changed, alias()], NOW)
        assert all(job.id != 4 for job in candidates(store, NOW))
    assert run(home, capsys, "prepare", "4") == (
        1, {"job_id": 4, "status": "blocked", "reason": "duplicate_application"},
    )


def test_explicitly_resetting_the_original_job_allows_a_new_attempt(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
        store.set_status(1, "new")
    assert run(home, capsys, "prepare", "1")[0] == 0


LINKEDIN = "https://www.linkedin.com/jobs/view/42/"
LINKEDIN_COPY = "https://in.linkedin.com/jobs/view/engineer-at-acme-42?trk=feed"
WORKDAY = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Engineer_JR42"
WORKDAY_COPY = "https://wd5.myworkdaysite.com/en-US/recruiting/acme/External/job/Delhi/Dev_JR42/apply/applyManually"
OTHER = "https://careers.example.org/jobs?id=42"


@pytest.mark.parametrize(("source", "url", "copy", "different"), [
    ("linkedin", LINKEDIN, LINKEDIN_COPY, "https://www.linkedin.com/jobs/view/420?trk=feed"),
    ("linkedin", LINKEDIN, "https://linkedin.com/jobs/search/?currentJobId=42&start=1",
     "https://linkedin.com/jobs/search/?currentJobId=42&currentJobId=43"),
    ("workday", WORKDAY, WORKDAY_COPY, WORKDAY.replace("External", "Campus")),
    ("workday", WORKDAY, WORKDAY_COPY, WORKDAY.replace("acme.", "beta.")),
    ("workday", WORKDAY, WORKDAY_COPY, WORKDAY.replace("JR42", "JR420")),
    ("other", OTHER, OTHER, OTHER.replace("42", "420")),
])
def test_posting_aliases_share_history_ranking_and_outreach(tmp_path, source, url, copy, different):
    with Store(tmp_path / "jobs.db") as store:
        original = Job(source, "original", "Engineer", "Acme", url)
        board = Job("board", "copy", "Engineer", "Acme", copy)
        other = Job("board", "other", "Engineer", "Acme", different)
        store.upsert_jobs([board, original, other], NOW)
        assert board.posting_key == original.posting_key != other.posting_key
        assert len(candidates(store, NOW)) == 2
        if source != "other":
            assert [job.source for job in candidates(store, NOW)] == [source, "board"]
        store.set_status(2, "applied", at=NOW)
        assert [job.key for job in candidates(store, NOW)] == [other.key]
        store.set_status(2, "new", at=NOW)
        assert [job.key for job in candidates(store, NOW)] == [other.key]
        excluded = store.outreach_exclusions("Emailed ")
        assert board.posting_key in excluded and other.posting_key not in excluded
        assert store.application_conflict(1, copy)
        assert not store.application_conflict(3, different)
        assert [job.id for job in store.application_matches(url)] == [1, 2]
        assert not store.record_application(board)[1]
        assert len(store.receipts(2)) == 1


def test_email_notes_match_aliases_without_treating_text_as_a_pattern(tmp_path):
    with Store(tmp_path / "jobs.db") as store:
        job = Job("linkedin", "42", "Engineer", "Acme", LINKEDIN_COPY)
        store.upsert_jobs([job], NOW)
        store.add_note(1, "Emailed John")
        assert job.posting_key not in store.outreach_exclusions("Emailed %")
        assert job.key in store.outreach_exclusions("Emailed ")
        assert Job("manual", "abc", "Engineer", "Acme", LINKEDIN).posting_key in store.outreach_exclusions("Emailed ")


def test_linkedin_requires_a_job_id_on_a_linkedin_host():
    def key(url):
        return Job("board", "1", "Engineer", "Acme", url).posting_key

    assert key("https://linkedin.com/jobs/view/42?trk=feed") == key(LINKEDIN)
    for url in ("https://www.linkedin.com.example.org/jobs/view/42", "https://me@linkedin.com/jobs/view/42",
                "https://linkedin.com:444/jobs/view/42", "https://www.linkedin.com/jobs/view/42/other",
                "https://www.linkedin.com/jobs/view/042", "https://www.linkedin.com/jobs/view/role-42a"):
        assert key(url) != key(LINKEDIN)


@pytest.mark.parametrize(("source", "url", "alias"), [
    ("workday", WORKDAY, WORKDAY_COPY), ("linkedin", LINKEDIN, LINKEDIN_COPY),
])
def test_conflicting_source_ids_skip_only_different_postings(tmp_path, source, url, alias):
    with Store(tmp_path / "jobs.db") as store:
        original = Job(source, "a", "Engineer", "Acme", url)
        store.upsert_jobs([original], NOW)
        store.upsert_jobs([Job(source, "a", "Engineer", "Acme", alias)], NOW)
        assert store.save_fetched([Job(source, "a", "Engineer", "Acme", url.replace("42", "43"))], NOW) == (
            [], 0, {original.key}
        )
        assert store.get_job(1).url == alias
