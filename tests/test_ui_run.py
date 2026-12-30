"""What the Run screen gets: hirejutsu run and watch from the app, in the background, and how they went."""

import re
import time
from datetime import date, datetime, timezone

import pytest

from hirejutsu import http, sources
from hirejutsu.http import PAUSES_NAME, Pauses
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
        return [
            Job("demo", str(n), f"Python Engineer {n}", f"Company {n}", f"https://x/{n}", description="python")
            for n in range(3)
        ]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  skills: [python]\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home, ROUTES) as client:
        yield client
        # No task may outlive the fake sources.
        finish(client)


def finish(client) -> dict:
    """The last task as the app sees it, once it has finished."""
    deadline = time.monotonic() + 10
    while True:
        task = client.get("/api/task")["task"]
        if not task or not task["running"]:
            return task
        assert time.monotonic() < deadline, f"{task['name']} did not finish"
        time.sleep(0.02)


def test_run_now_fetches_picks_and_writes_the_reports_in_the_background(client, home):
    started = client.post("/api/run")["task"]
    assert (started["id"], started["name"]) == (1, "Run now")
    task = finish(client)
    assert (task["error"], task["result"]["summary"]) == ("", "Added 3 picks.")
    picks = task["result"]["picks"]
    assert [pick["number"] for pick in picks] == [1, 2, 3]
    assert sorted(pick["title"] for pick in picks) == ["Python Engineer 0", "Python Engineer 1", "Python Engineer 2"]
    assert picks[0]["source"] == "demo" and picks[0]["status"] == "new"
    assert all(pick["stage"] is None for pick in picks)
    assert (home / "reports" / f"{date.today().isoformat()}.md").exists()


def run(client, body=None) -> dict:
    """What a run started from the app came to."""
    client.post("/api/run", body)
    task = finish(client)
    assert task["error"] == ""
    return task["result"]


def test_a_second_run_keeps_the_earlier_picks(client):
    run(client)
    result = run(client)
    assert (result["summary"], result["picks"]) == ("Kept 3 picks from earlier today, added 0.", [])


def test_a_run_without_matches_says_how_to_get_some(client, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {})
    result = run(client)
    assert result["summary"] == "No matching jobs today. Add sources or skills and try again."
    assert (result["picks"], result["sources"]) == ([], [])


class Broken(Source):
    name = "broken"

    def fetch(self):
        raise RuntimeError("the board is down")


def test_run_stops_on_total_failure_and_allows_a_manual_offline_run(client, home, posts, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "42", "Python Engineer", "Acme", "https://x/42", description="python")],
                          datetime.now(timezone.utc))
    monkeypatch.setattr(sources, "SOURCES", {"broken": Broken})
    client.post("/api/run")
    assert "No source could be fetched" in finish(client)["error"]
    assert posts == []
    assert len(run(client, {"fetch": False})["picks"]) == 1


def test_a_run_says_each_source_as_it_is_fetched(client, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo, "broken": Broken})
    client.post("/api/run")
    lines = finish(client)["lines"]
    assert lines[0] == "Fetching from 2 sources"
    # Sources are fetched side by side, so either can be done first.
    done = [line.rpartition(", ") for line in lines[1:3]]
    assert [count for _, _, count in done] == ["1 of 2", "2 of 2"]
    assert sorted(what for what, _, _ in done) == ["Could not fetch broken", "Fetched demo"]
    assert lines[3:] == ["Found 3 jobs, 3 new", "Picking today's best", "Writing the reports"]


def test_a_run_says_what_each_source_found(client, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo, "broken": Broken})
    rows = run(client)["sources"]
    assert [(row["source"], row["found"], row["new"], row["problem"]) for row in rows] == [
        ("broken", 0, 0, "RuntimeError: the board is down"),
        ("demo", 3, 3, ""),
    ]
    assert all(re.fullmatch(r"\d+\.\d", row["seconds"]) for row in rows)


def test_a_run_names_the_sites_being_left_alone(client, home):
    until = Pauses(home / PAUSES_NAME).add("boards.example", None)
    assert run(client)["paused"] == [f"boards.example until {until.astimezone():%d %b %H:%M}"]


class Taken(Source):
    """The demo career page, which no longer lists the jobs at Company 1 and Company 2."""

    name = "demo"

    def fetch(self):
        self.listings = {"Company 1": set(), "Company 2": set()}
        return []


def test_a_run_counts_the_postings_taken_down_and_names_those_you_went_for(client, home, monkeypatch):
    run(client)
    with Store(home / "hirejutsu.db") as store:
        applied = next(job for job in store.find_jobs() if job.company == "Company 1")
        store.set_status(applied.id, "applied")
    monkeypatch.setattr(sources, "SOURCES", {"demo": Taken})
    result = run(client)
    assert result["closed"] == 2
    assert result["taken_down"] == ["Taken down: Python Engineer 1 at Company 1 (applied today)"]


class LinkedIn(Source):
    name = "linkedin"
    label = "LinkedIn"

    def fetch(self):
        return [Job("linkedin", "1", "Python Engineer", "Acme", "https://www.linkedin.com/jobs/view/1",
                    description="Python. Apply at https://jobs.lever.co/acme/1")]


def test_a_run_says_which_companies_it_added_and_where_it_saved_the_reports(client, home, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"linkedin": LinkedIn})
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("companies:\n  builtin: false\n")
    result = run(client)
    assert result["companies"] == ["Added Acme (lever:acme) from a pick on LinkedIn."]
    day = date.today().isoformat()
    assert result["files"] == [str(home / "reports" / f"{day}.md"), str(home / "reports" / f"{day}.html")]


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


def test_run_says_which_notify_channels_new_picks_go_to(client, posts):
    assert client.get("/api/run") == {"channels": ["Discord"]}


def test_run_says_when_no_notify_channel_is_on(client):
    assert client.get("/api/run") == {"channels": []}


def test_a_run_sends_the_new_picks_to_the_notify_channels(client, posts):
    assert run(client)["sent"] == [{"channel": "Discord", "error": ""}]
    assert len(posts) == 1 and posts[0].startswith(f"hirejutsu: 3 picks for {date.today().isoformat()}\n")
    assert finish(client)["lines"][-1] == "Sending the new picks"


def test_a_run_sends_only_what_is_new(client, posts):
    run(client)
    posts.clear()
    assert (run(client)["sent"], posts) == ([], [])


def test_a_run_sends_nothing_when_asked_not_to(client, posts):
    assert (run(client, {"notify": False})["sent"], posts) == ([], [])


def test_a_channel_that_fails_says_why(client, posts, monkeypatch):
    monkeypatch.delenv("HIREJUTSU_DISCORD_WEBHOOK")
    assert run(client)["sent"] == [
        {"channel": "Discord", "error": "notify.discord: environment variable HIREJUTSU_DISCORD_WEBHOOK is not set"},
    ]


def test_notify_and_fetch_are_true_or_false(client):
    for name, value in (("notify", "no"), ("fetch", 0)):
        response = client.send("POST", "/api/run", {name: value})
        assert (response.status, response.json) == (400, {"error": f"{name} must be true or false"})
    assert client.get("/api/task") == {"task": None}


def test_pick_again_picks_from_the_jobs_already_saved(client, home):
    with Store(home / "hirejutsu.db") as store:
        saved = Job("demo", "9", "Python Engineer 9", "Company 9", "https://x/9", description="python")
        store.upsert_jobs([saved], datetime.now(timezone.utc))
    assert client.post("/api/run", {"fetch": False})["task"]["name"] == "Pick again"
    task = finish(client)
    assert task["lines"] == ["Picking today's best", "Writing the reports"]
    assert [pick["title"] for pick in task["result"]["picks"]] == ["Python Engineer 9"]
    assert task["result"]["sources"] is None
    assert client.get("/api/status")["fetched"] == "No jobs fetched yet"


def test_a_run_without_a_resume_fails_before_fetching(client, home):
    (home / "resume.txt").unlink()
    client.post("/api/run")
    assert finish(client)["error"].startswith("Resume not found")
    assert client.get("/api/status")["fetched"] == "No jobs fetched yet"
