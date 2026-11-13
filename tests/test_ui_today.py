"""What the Today screen gets: the day's picks and what to do today."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from uiclient import AppClient

REASONS = ["Skills: python, django", "Apply on Acme's careers page: https://jobs.lever.co/acme"]


def job(external_id, **fields):
    values = {"title": f"Engineer {external_id}", "company": f"Company {external_id}",
              "url": f"https://x/{external_id}"}
    values.update(fields)
    return Job("lever", external_id, **values)


@pytest.fixture
def home(tmp_path):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            job("a", title="Backend Engineer", company="Acme", location="Pune", remote=True,
                posted_at=now - timedelta(days=2), salary_min=1800000, salary_max=2500000, salary_currency="INR",
                salary_period="year"),
            job("b", url="javascript:alert(1)"),
            job("c"),
        ], now)
        store.record_picks(datetime.now().astimezone().date(),
                           [Match(store.get_job(1), 0.82, REASONS), Match(store.get_job(2), 0.5, [])])
        store.set_status(2, "applied")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def test_today_has_the_picks_in_order_with_what_the_screen_shows(client):
    data = client.get("/api/today")
    day = datetime.now().astimezone().date()
    assert (data["day"], data["date"]) == (day.isoformat(), f"{day:%A}, {day.day} {day:%B}")
    first, second = data["picks"]
    assert first == {
        "number": 1, "id": 1, "title": "Backend Engineer", "company": "Acme", "place": "Pune", "remote": True,
        "salary": "INR 18,00,000 - 25,00,000 / year", "posted": "2 days ago", "source": "Lever career pages",
        "score": 0.82,
        "status": "new", "url": "https://x/a", "reasons": REASONS,
    }
    assert (second["number"], second["id"], second["status"], second["remote"]) == (2, 2, "applied", False)


def test_a_pick_whose_link_is_not_a_web_link_gets_none(client):
    assert client.get("/api/today")["picks"][1]["url"] == "#"


def test_a_day_without_picks_has_none(tmp_path):
    with AppClient(tmp_path) as client:
        assert client.get("/api/today")["picks"] == []
