from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.companies import ATSES
from hirejutsu.learning import channel, load_applications
from hirejutsu.models import Job, Match
from hirejutsu.outreach import sent_note
from hirejutsu.referrals import asked_note
from hirejutsu.store import Store

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def job(name, source="lever", **kwargs):
    fields = {"title": f"Engineer {name}", "company": name, "url": f"https://x/{name}"}
    fields.update(kwargs)
    return Job(source, name, **fields)


def days_ago(days):
    return NOW - timedelta(days=days)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def ids(store):
    return {stored.external_id: stored.id for stored in store.find_jobs()}


def test_each_application_knows_when_you_applied_and_when_they_answered(store):
    store.upsert_jobs([job("a"), job("b"), job("c")], days_ago(30))
    found = ids(store)
    store.set_status(found["a"], "saved", at=days_ago(20))
    store.set_status(found["a"], "applied", at=days_ago(19))
    store.set_status(found["a"], "interview", at=days_ago(10))
    store.set_status(found["a"], "rejected", at=days_ago(5))
    store.set_status(found["b"], "applied", at=days_ago(3))
    store.set_status(found["c"], "skipped", at=days_ago(3))
    applications = load_applications(store)
    assert [(application.job.external_id, application.applied, application.answered)
            for application in applications] == [("a", days_ago(19), days_ago(10)), ("b", days_ago(3), None)]


def test_a_rejection_is_an_answer(store):
    store.upsert_jobs([job("a")], days_ago(30))
    store.set_status(ids(store)["a"], "applied", at=days_ago(9))
    store.set_status(ids(store)["a"], "rejected", at=days_ago(2))
    [application] = load_applications(store)
    assert application.answered == days_ago(2)


def test_a_referral_ask_counts_when_made_before_or_soon_after_applying(store):
    store.upsert_jobs([job("before"), job("soon"), job("late"), job("none")], days_ago(30))
    found = ids(store)
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(20))
    store.add_note(found["before"], asked_note("Priya Sharma"), at=days_ago(22))
    store.add_note(found["soon"], asked_note("Priya Sharma"), at=days_ago(17))
    store.add_note(found["late"], asked_note("Priya Sharma"), at=days_ago(10))
    store.add_note(found["none"], "recruiter called", at=days_ago(19))
    asked = {application.job.external_id: application.asked for application in load_applications(store)}
    assert asked == {"before": True, "soon": True, "late": False, "none": False}


def test_a_recruiter_email_counts_when_sent_before_or_soon_after_applying(store):
    store.upsert_jobs([job("soon"), job("late"), job("asked")], days_ago(30))
    found = ids(store)
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(20))
    store.add_note(found["soon"], sent_note(["jane@acme.com"]), at=days_ago(19))
    store.add_note(found["late"], sent_note(["jane@acme.com"]), at=days_ago(5))
    store.add_note(found["asked"], asked_note("Priya Sharma"), at=days_ago(19))
    emailed = {application.job.external_id: application.emailed for application in load_applications(store)}
    assert emailed == {"soon": True, "late": False, "asked": False}


def test_an_application_knows_when_the_job_came_from_a_fresh_alert(store):
    store.upsert_jobs([job("alerted"), job("picked")], days_ago(30))
    found = ids(store)
    store.record_alerts([found["alerted"]], days_ago(30))
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(29))
    alerted = {application.job.external_id: application.alerted for application in load_applications(store)}
    assert alerted == {"alerted": True, "picked": False}


def test_an_application_keeps_the_score_the_job_was_picked_with(store):
    store.upsert_jobs([job("picked"), job("found")], days_ago(30))
    found = ids(store)
    store.record_picks(days_ago(30).date(), [Match(store.get_job(found["picked"]), 0.64)])
    for job_id in found.values():
        store.set_status(job_id, "applied", at=days_ago(29))
    scores = {application.job.external_id: application.score for application in load_applications(store)}
    assert scores == {"picked": 0.64, "found": None}


@pytest.mark.parametrize("source", ATSES)
def test_jobs_from_the_ats_sources_come_from_career_pages(source):
    assert channel(source) == "career page"


@pytest.mark.parametrize("source", ["linkedin", "naukri", "indeed", "remoteok", "weworkremotely", "hackernews"])
def test_jobs_from_the_big_and_remote_boards_come_from_job_boards(source):
    assert channel(source) == "job board"
