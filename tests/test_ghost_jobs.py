from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job, Profile
from hirejutsu.ranking import RANKING_DEFAULTS, breakdown, rank

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)
PROFILE = Profile(skills=["python"])


def days_ago(days):
    return NOW - timedelta(days=days)


def job(external_id, title="Engineer", company="Acme", description="python", **fields):
    return Job("demo", external_id, title, company, f"https://x/{external_id}", description=description,
               id=int(external_id), **fields)


def settings(**kwargs):
    return {**RANKING_DEFAULTS, **kwargs}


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
