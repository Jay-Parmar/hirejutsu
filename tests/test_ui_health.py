"""What the Health screen gets: the checks doctor makes, and a test message to the notify channels."""

import time
from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu import http, schedule, sources
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.store import Store
from hirejutsu.ui import api
from uiclient import AppClient

# The app's routes, found before the fake sources leave pkgutil nothing to find.
ROUTES = api.routes()


class Demo(Source):
    name = "demo"

    def fetch(self):
        return [Job("demo", "1", "Python Engineer", "Acme", "https://x/1", description="python")]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    """One source, and a PC with nothing scheduled, whose real scheduler no test asks."""
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Backend Engineer\nPython, Django, PostgreSQL, Docker, AWS", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home, ROUTES) as client:
        yield client


def test_health_has_every_check_doctor_makes(client):
    checks = client.get("/api/health")["checks"]
    assert [check["part"] for check in checks] == [
        "python", "config", "resume", "applicant", "sources", "last fetch", "schedule", "notify", "ai", "outreach",
        "referrals", "tailor", "sites",
    ]
    found = {check["part"]: check for check in checks}
    assert found["sources"] == {"status": "ok", "part": "sources", "detail": "1 on: demo"}
    assert found["schedule"] == {
        "status": "warn", "part": "schedule", "detail": "not scheduled, run 'hirejutsu schedule install'",
    }


def test_health_distinguishes_empty_partial_and_failed_fetches(client, home):
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "1", "Developer", "Acme", "https://x/1",
                               description="Python", detail_revision="v1")], yesterday)
        store.log_fetch("demo", yesterday, 1, 8, 1)
        store.log_fetch("demo", now - timedelta(minutes=2), 1, 2, 0, warning="partial")
        partial, = client.get("/api/health")["sources"]
        assert partial == {"source": "demo", "status": "partial", "found": 2, "change": None,
                           "last_complete": yesterday.astimezone().strftime("%d %b %Y %H:%M"), "oldest_hours": 24}
        store.log_fetch("demo", now - timedelta(minutes=1), 1, 0, 0, "offline")
        failed, = client.get("/api/health")["sources"]
        assert failed["status"] == "failed" and failed["found"] is None
        assert failed["last_complete"] == partial["last_complete"]
        store.log_fetch("demo", now, 1, 0, 0)
    empty, = client.get("/api/health")["sources"]
    assert (empty["status"], empty["found"], empty["change"]) == ("empty", 0, -8)


def test_retry_saves_jobs_without_picking_or_sending(client, home, posts):
    with Store(home / "hirejutsu.db") as store:
        store.log_fetch("demo", datetime.now(timezone.utc), 1, 0, 0, "offline")
        task = client.post("/api/health/retry")["task"]
        deadline = time.monotonic() + 10
        while task["running"]:
            assert time.monotonic() < deadline
            time.sleep(0.02)
            task = client.get("/api/task")["task"]
        assert not task["error"]
        assert len(store.find_jobs()) == 1
        assert store.pick_count() == 0
        assert not store.failed_sources()
    assert posts == []


@pytest.fixture
def posts(home, monkeypatch):
    """Discord turned on, and what the HTTP client would post to it, kept instead of sent."""
    sent = []

    def keep(self, url, json=None, data=None, headers=None):
        sent.append(json["content"])
        return ""

    monkeypatch.setattr(http.Client, "post", keep)
    monkeypatch.setenv("HIREJUTSU_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/1/abc")
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("notify:\n  discord:\n    enabled: true\n")
    return sent


def test_a_test_message_goes_to_every_notify_channel_that_is_on(client, posts):
    assert client.post("/api/health/message") == {"sent": [{"channel": "Discord", "error": ""}]}
    assert posts == ["hirejutsu: test message\n\nIf you can read this, hirejutsu can reach you here."]


def test_a_test_message_says_why_a_channel_failed(client, posts, monkeypatch):
    monkeypatch.delenv("HIREJUTSU_DISCORD_WEBHOOK")
    assert client.post("/api/health/message") == {"sent": [
        {"channel": "Discord", "error": "notify.discord: environment variable HIREJUTSU_DISCORD_WEBHOOK is not set"},
    ]}
    assert posts == []


def test_a_test_message_with_no_channel_on_says_how_to_turn_one_on(client):
    response = client.send("POST", "/api/health/message")
    assert (response.status, response.json) == (
        400, {"error": "Nothing sent. Turn on a channel under notify in config.yaml with enabled: true."},
    )


def test_health_of_a_new_data_folder_says_to_start_with_init(tmp_path):
    with AppClient(tmp_path, ROUTES) as client:
        checks = client.get("/api/health")["checks"]
    assert [(check["part"], check["status"]) for check in checks] == [("python", "ok"), ("config", "fail")]
    assert "hirejutsu init" in checks[1]["detail"]
