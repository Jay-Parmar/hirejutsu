"""Description freshness across normal LinkedIn searches and outreach runs."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)
DETAIL = Job("linkedin", "1", "Engineer", "Acme", "https://linkedin.com/jobs/view/1",
             location="Pune", description="Python and SQL", remote=True, posted_at=NOW,
             salary_min=91000, salary_currency="USD", salary_period="year")
SUMMARY = replace(DETAIL, description="", remote=None, salary_min=None, salary_currency="", salary_period="",
                  tags=["linkedin-window-hours:24"])


def test_summary_refreshes_the_window_but_not_the_detail_clock(tmp_path):
    with Store(tmp_path / "jobs.db") as store:
        store.upsert_jobs([DETAIL], NOW)
        for hours in (1, 23):
            seen = NOW + timedelta(hours=hours)
            saved, added, skipped = store.save_fetched([SUMMARY], seen)
            assert not skipped and added == 0
            job = store.get_job(1)
            assert job.description == saved[0].description == DETAIL.description
            assert job.salary_min == 91000 and job.remote is True
            assert job.tags == SUMMARY.tags and job.last_seen == seen
            assert not store.recent_details("linkedin", NOW)
        store.upsert_jobs([SUMMARY], NOW + timedelta(days=1))
        assert not store.get_job(1).description
        assert not SUMMARY.description


def test_details_arriving_after_a_summary_have_their_own_expiry(tmp_path):
    with Store(tmp_path / "jobs.db") as store:
        store.upsert_jobs([SUMMARY], NOW - timedelta(days=4))
        saved, _, _ = store.save_fetched([DETAIL, SUMMARY], NOW)
        assert saved[0].description == DETAIL.description
        store.upsert_jobs([replace(SUMMARY, salary_max=120000, salary_currency="EUR")], NOW + timedelta(hours=2))
        job = store.get_job(1)
        assert job.description == DETAIL.description
        assert job.salary_max == 120000 and job.salary_currency == "EUR" and job.salary_min is None
        store.upsert_jobs([replace(DETAIL, description="Go")], NOW + timedelta(hours=3))
        store.upsert_jobs([SUMMARY], NOW + timedelta(hours=25))
        assert store.get_job(1).description == "Go"


@pytest.mark.parametrize("change", [
    {"title": "Designer"}, {"url": "https://linkedin.com/jobs/view/2"}, {"company": "Other"},
    {"location": "Delhi"}, {"posted_at": NOW + timedelta(days=1)}, {"source": "indeed"},
])
def test_different_listing_does_not_inherit_old_evidence(tmp_path, change):
    with Store(tmp_path / "jobs.db") as store:
        store.upsert_jobs([replace(DETAIL, source=change.get("source", "linkedin"))], NOW)
        store.upsert_jobs([replace(SUMMARY, **change)], NOW + timedelta(hours=1))
        assert not store.get_job(1).description
