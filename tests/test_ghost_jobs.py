from datetime import datetime, timedelta, timezone

from hirejutsu.models import Job, Profile
from hirejutsu.ranking import RANKING_DEFAULTS, rank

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
