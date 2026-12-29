"""What the page shell gets from the server."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api import shell
from uiclient import AppClient


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def test_the_status_says_when_no_jobs_were_fetched(client):
    assert client.get("/api/status") == {"fetched": "No jobs fetched yet", "left": 0}


def test_the_status_counts_the_picks_of_the_day_still_new(tmp_path, client):
    now = datetime.now(timezone.utc)
    jobs = [Job("lever", key, f"Engineer {key}", "Acme", f"https://x/{key}") for key in "abc"]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, now)
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(n), 0.5, []) for n in (1, 2, 3)])
        store.set_status(2, "applied")
    assert client.get("/api/status")["left"] == 2


def test_the_status_says_when_jobs_were_last_fetched(tmp_path, client):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("greenhouse", now, 3.0, 40, 5)
        store.log_fetch("greenhouse", now + timedelta(hours=1), 1.0, 0, 0, "offline")
        store.log_fetch("lever", now - timedelta(days=3), 2.0, 10, 1)
    fetched = client.get("/api/status")["fetched"]
    assert fetched.startswith("Jobs fetched ") and fetched.endswith(f" at {now.astimezone():%H:%M}")


def test_a_web_link_opens_in_your_own_browser(client, monkeypatch):
    opened = []
    monkeypatch.setattr(shell, "open_url", opened.append)
    assert client.post("/api/open", {"url": "https://jobs.lever.co/acme/1"}) == {}
    assert client.post("/api/open", {"url": "HTTP://acme.example/careers"}) == {}
    assert opened == ["https://jobs.lever.co/acme/1", "HTTP://acme.example/careers"]


def test_only_web_links_are_opened(client, monkeypatch):
    opened = []
    monkeypatch.setattr(shell, "open_url", opened.append)
    for url in ("file:///C:/Windows/System32/calc.exe", "C:\\Windows\\System32\\calc.exe", "javascript:alert(1)",
                "ms-settings:", "", "https://acme.example/ --flag", "https://acme.example/\n",
                'https://acme.example/" --flag', "https://acme.example/\x00", "https://acme.example/\x7f"):
        response = client.send("POST", "/api/open", {"url": url})
        assert (response.status, response.json) == (400, {"error": "Only web links can be opened"})
    response = client.send("POST", "/api/open", {"url": ["https://acme.example"]})
    assert (response.status, response.json) == (400, {"error": "url must be text"})
    assert opened == []


def test_quit_answers_then_stops_the_server(client):
    assert client.post("/api/quit") == {}
    client.thread.join(10)
    assert not client.thread.is_alive()


def test_fetch_times_read_the_way_you_would_say_them():
    now = datetime(2026, 11, 13, 15, 0).astimezone()
    assert shell.fetched(now.replace(hour=9, minute=2), now) == "Jobs fetched today at 09:02"
    assert shell.fetched(now - timedelta(days=1), now) == "Jobs fetched yesterday at 15:00"
    assert shell.fetched(now - timedelta(days=3), now) == "Jobs fetched on 10 November at 15:00"
