from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.cli import main
from hirejutsu.models import Job, Profile
from hirejutsu.ranking import RANKING_DEFAULTS, breakdown, rank
from hirejutsu.store import Store

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(skills=["python"])


def days_ago(days):
    return NOW - timedelta(days=days)


def job(external_id, title="Engineer", company="Acme", description="python", **fields):
    return Job("demo", external_id, title, company, f"https://x/{external_id}", description=description,
               id=int(external_id), **fields)


def settings(**kwargs):
    return {**RANKING_DEFAULTS, **kwargs}


def career_job(external_id, title="Backend Engineer", location="Pune, India", source="greenhouse"):
    return Job(source, external_id, title, "Acme", f"https://acme.test/{external_id}", location=location)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def take_down(store, job, seen, gone):
    """Save a job first seen on day seen, which its board stopped listing on day gone."""
    store.upsert_jobs([job], seen)
    store.record_listings(job.source, {job.company: set()}, gone)


def listed_since(store, job):
    """When a job first seen 2 days ago counts as listed from."""
    store.upsert_jobs([job], days_ago(2))
    return next(found.listed_since for found in store.find_jobs() if found.key == job.key)


def test_a_refreshed_post_date_does_not_make_a_job_new():
    refreshed = job("1", posted_at=days_ago(1), first_seen=days_ago(6))
    match = rank([refreshed], PROFILE, settings(weights={"freshness": 1}, half_life_days=3), now=NOW)[0]
    assert match.score == 0.25


def test_age_limit_counts_from_first_seen():
    jobs = [
        job("1", company="A", first_seen=days_ago(20)),
        job("2", company="B", posted_at=days_ago(2), first_seen=days_ago(20)),
        job("3", company="C", first_seen=days_ago(5)),
        job("4", company="D"),
    ]
    matches = rank(jobs, PROFILE, settings(max_age_days=14), now=NOW)
    assert sorted(match.job.external_id for match in matches) == ["3", "4"]


@pytest.mark.parametrize("dates, reason", [
    ({"posted_at": days_ago(2), "first_seen": days_ago(1)}, "Posted 2 days ago"),
    ({"posted_at": NOW - timedelta(hours=1), "first_seen": NOW - timedelta(hours=2)}, "Posted today"),
    ({"posted_at": days_ago(2), "first_seen": days_ago(35)}, "Listed for 35 days"),
    ({"first_seen": days_ago(3)}, "Listed for 3 days"),
    ({"first_seen": days_ago(1)}, "Listed for 1 day"),
    ({"first_seen": NOW - timedelta(hours=2)}, "First seen today"),
])
def test_reason_says_how_long_a_job_has_been_listed(dates, reason):
    assert rank([job("1", **dates)], PROFILE, settings(), now=NOW)[0].reasons[-1] == reason


@pytest.mark.parametrize("dates, problem", [
    ({"posted_at": days_ago(20), "first_seen": days_ago(1)}, "posted 20 days ago"),
    ({"posted_at": days_ago(2), "first_seen": days_ago(35)}, "listed for 35 days"),
])
def test_age_filter_is_worded_like_the_reason(dates, problem):
    result = breakdown(job("1", **dates), [], PROFILE, settings(max_age_days=14), now=NOW)
    assert ("max_age_days", problem) in result.checks


def test_a_repost_is_as_old_as_its_first_copy():
    repost = job("1", posted_at=days_ago(2), first_seen=days_ago(2), listed_since=days_ago(40))
    assert rank([repost], PROFILE, settings(), now=NOW)[0].reasons[-1] == "Reposted, first seen 40 days ago"
    assert rank([repost], PROFILE, settings(max_age_days=14), now=NOW) == []
    result = breakdown(repost, [], PROFILE, settings(max_age_days=14), now=NOW)
    assert ("max_age_days", "reposted, first seen 40 days ago") in result.checks


def test_a_job_posted_again_after_it_was_taken_down_is_a_repost(store):
    take_down(store, career_job("1"), days_ago(40), days_ago(3))
    assert listed_since(store, career_job("2")) == days_ago(40)
    reposted = next(found for found in store.find_jobs() if found.external_id == "2")
    assert store.get_job(reposted.id).listed_since == days_ago(40)


def test_a_job_counts_from_its_own_first_sighting_without_earlier_copies(store):
    assert listed_since(store, career_job("1")) == days_ago(2)


@pytest.mark.parametrize("earlier", [
    career_job("1", location="Mumbai, India"),
    career_job("1", title="Frontend Engineer"),
    career_job("1", source="lever"),
])
def test_other_jobs_taken_down_are_not_earlier_copies(store, earlier):
    take_down(store, earlier, days_ago(40), days_ago(3))
    assert listed_since(store, career_job("2")) == days_ago(2)


def test_places_are_compared_without_case_or_punctuation(store):
    take_down(store, career_job("1", location="pune,  INDIA"), days_ago(40), days_ago(3))
    assert listed_since(store, career_job("2", location="Pune - India")) == days_ago(40)


def test_copies_first_seen_more_than_90_days_earlier_do_not_count(store):
    take_down(store, career_job("1"), days_ago(100), days_ago(60))
    take_down(store, career_job("2"), days_ago(50), days_ago(10))
    assert listed_since(store, career_job("3")) == days_ago(50)


def test_jobs_never_taken_down_are_not_earlier_copies(store):
    store.upsert_jobs([career_job("1")], days_ago(40))
    assert listed_since(store, career_job("2")) == days_ago(2)


def test_explain_shows_a_repost_caught_by_the_age_filter(tmp_path, capsys):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  skills: [python]\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        take_down(store, career_job("1"), now - timedelta(days=40), now - timedelta(days=3))
        store.upsert_jobs([career_job("2")], now - timedelta(days=2))
    assert main(["--home", str(tmp_path), "explain", "2"]) == 0
    assert "max_age_days: failed, reposted, first seen 40 days ago" in capsys.readouterr().out


def test_two_openings_listed_at_the_same_time_are_not_copies(store):
    store.upsert_jobs([career_job("1")], days_ago(40))
    store.upsert_jobs([career_job("2")], days_ago(2))
    store.record_listings("greenhouse", {"Acme": {"greenhouse:1", "greenhouse:2"}}, days_ago(2))
    store.record_listings("greenhouse", {"Acme": {"greenhouse:2"}}, days_ago(1))
    assert next(found.listed_since for found in store.find_jobs() if found.external_id == "2") == days_ago(2)


@pytest.mark.parametrize("title", [
    "Talent Pool - Software Engineers",
    "Join our Talent Community",
    "General Application",
    "Open Application (Engineering)",
    "Spontaneous application",
    "Expression of Interest: Data Engineer",
    "Software Engineer - Future Opportunities",
    "Join our talent network",
    "Backend Engineer (Evergreen)",
])
def test_evergreen_titles_are_skipped(title):
    assert rank([job("1", title=title)], PROFILE, settings(), now=NOW) == []


@pytest.mark.parametrize("title", ["Talent Acquisition Partner", "Applications Engineer", "Open Source Engineer"])
def test_real_openings_are_kept(title):
    assert rank([job("1", title=title)], PROFILE, settings(), now=NOW)


def test_evergreen_postings_can_be_kept():
    assert rank([job("1", title="Talent Pool")], PROFILE, settings(skip_evergreen=False), now=NOW)


def test_explain_names_the_evergreen_check():
    result = breakdown(job("1", title="General Application"), [], PROFILE, settings(), now=NOW)
    assert ("skip_evergreen", "title has general application") in result.checks


@pytest.mark.parametrize("description", [
    "This is an evergreen role. We are always looking for engineers who know python.",
    "We work in python. This evergreen requisition stays open all year.",
    "Python skills wanted. We are accepting applications for future openings in our team.",
    "This posting is for future opportunities, python preferred.",
])
def test_postings_that_say_they_are_evergreen_are_skipped(description):
    assert rank([job("1", description=description)], PROFILE, settings(), now=NOW) == []


@pytest.mark.parametrize("description", [
    "Python developer wanted. We may keep your CV on file for future openings.",
    "Python. Join our talent community to hear about future openings.",
    "We use python at Evergreen Health.",
])
def test_real_openings_that_mention_later_ones_are_kept(description):
    assert rank([job("1", description=description)], PROFILE, settings(), now=NOW)


def test_explain_quotes_the_evergreen_phrase():
    result = breakdown(job("1", description="Python. This is an evergreen role."), [], PROFILE, settings(), now=NOW)
    assert ("skip_evergreen", "mentions this is an evergreen role") in result.checks
