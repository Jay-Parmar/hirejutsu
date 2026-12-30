"""What the Today screen gets: the day's picks and what to do today."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from shutil import copyfile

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
        "score": 0.82, "stage": "unsupported",
        "status": "new", "closed": False, "url": "https://x/a", "reasons": REASONS,
    }
    assert (second["number"], second["id"], second["status"], second["remote"]) == (2, 2, "applied", False)
    assert second["stage"] is None
    assert data["queue"]["counts"] == client.get("/api/applications")["counts"]
    assert data["queue"]["earlier"] == 0


def test_a_pick_whose_link_is_not_a_web_link_gets_none(client):
    assert client.get("/api/today")["picks"][1]["url"] == "#"


def test_a_day_without_picks_has_none(tmp_path):
    with AppClient(tmp_path) as client:
        data = client.get("/api/today")
    assert (data["picks"], data["todo"]) == ([], [])
    assert data["queue"]["counts"]["all"] == 0
    assert not data["queue"]["preview"]


def test_previous_plans_are_visible_even_with_no_picks(client, home):
    (home / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.org\n")
    (home / "config.yaml").write_text("resume: resume.pdf\n")
    copyfile(Path(__file__).parent / "fixtures" / "resume.pdf", home / "resume.pdf")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job("d", url="https://jobs.lever.co/acme/d")], datetime.now(timezone.utc))
    client.post("/api/applications/4/prepare")
    data = client.get("/api/today")
    assert data["queue"]["counts"] == client.get("/api/applications")["counts"]
    assert data["queue"]["earlier"] == 1
    assert not data["queue"]["preview"]
    with Store(home / "hirejutsu.db") as store, store.conn:
        store.conn.execute("DELETE FROM picks")
        store.upsert_jobs([job("d", title="Senior Engineer", url="https://jobs.lever.co/acme/d")],
                          datetime.now(timezone.utc))
    queue = client.get("/api/today")["queue"]
    assert queue["counts"] == client.get("/api/applications")["counts"]
    assert queue["counts"]["changed"] == 1 and queue["counts"]["fill"] == 0
    assert queue["preview"] == [{"id": 4, "title": "Senior Engineer", "company": "Company d", "stage": "changed"}]


@pytest.fixture
def busy(home):
    """Today's picks, someone you know at Acme, one due follow-up and one quiet application."""
    (home / "people.yaml").write_text("- name: Priya Sharma\n  company: Acme\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.set_status(3, "applied", at=now - timedelta(days=12))
        store.upsert_jobs([job("d")], now)
        # Long enough ago to go to no reply, which only hirejutsu run and followups note.
        store.set_status(4, "applied", at=now - timedelta(days=40))
    return home


def test_today_says_what_to_apply_to_who_to_ask_and_what_to_follow_up_on(busy):
    with AppClient(busy) as client:
        assert client.get("/api/today")["todo"] == [
            "Apply to 1 pick: #1",
            "Ask 1 person for a referral: Priya Sharma at Acme",
            "Follow up on 1 job: Engineer c at Company c",
            "No reply to 1 application: Engineer d at Company d",
        ]


def test_reading_today_changes_nothing(busy):
    with Store(busy / "hirejutsu.db") as store:
        before = store.histories()
    with AppClient(busy) as client:
        client.get("/api/today")
    with Store(busy / "hirejutsu.db") as store:
        assert store.histories() == before


def test_closed_picks_keep_their_numbers_without_new_tasks(busy):
    now = datetime.now(timezone.utc)
    with Store(busy / "hirejutsu.db") as store:
        store.record_listings("lever", {"Acme": set(), "Company c": set()}, now)
        store.set_status(2, "new")
    with AppClient(busy) as client:
        picks = client.get("/api/today")["picks"]
        assert [(pick["number"], pick["closed"], pick["status"]) for pick in picks] == [
            (1, True, "new"), (2, False, "new"),
        ]
        assert picks[0]["reasons"] == []
        assert client.get("/api/status")["left"] == 1
        todo = client.get("/api/followups")
        assert [item["number"] for item in todo["apply"]] == [2]
        assert todo["asks"] == []
        assert [item["id"] for item in todo["due"]] == [3]
        assert [item["id"] for item in todo["quiet"]] == [4]
