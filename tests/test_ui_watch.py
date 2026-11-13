"""What Check for new jobs gets: hirejutsu watch from the app, in the background, and what it found."""

import time
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import http, sources
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.ui import api
from uiclient import AppClient

# The app's routes, found before the fake sources leave pkgutil nothing to find.
ROUTES = api.routes()
SKILLS = ["Python", "Django", "Flask", "Docker", "AWS"]


class Lever(Source):
    """A company career page source. Tests post jobs to it."""

    name = "lever"
    jobs: list[Job] = []

    def fetch(self):
        return list(self.jobs)


class RemoteOk(Source):
    """A job board, which a watch leaves alone."""

    name = "remoteok"

    def fetch(self):
        return [Job("remoteok", "1", "Python Engineer", "Board Co", "https://remoteok.com/1", description="Python")]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"lever": Lever, "remoteok": RemoteOk})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(Lever, "jobs", [])


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    config = (f"resume: resume.txt\nprofile:\n  titles: [Backend Engineer]\n  skills: [{', '.join(SKILLS)}]\n"
              "  locations: [remote, Bengaluru]\nranking:\n  top: 2\n")
    (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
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


def post(company, skills, **kwargs):
    """Post a job at company on Lever that mentions the first few of SKILLS, two hours ago."""
    fields = {"description": " ".join(SKILLS[:skills]), "posted_at": datetime.now(timezone.utc) - timedelta(hours=2)}
    fields.update(kwargs)
    slug = company.lower()
    Lever.jobs.append(Job("lever", slug, "Backend Engineer", company, f"https://jobs.lever.co/{slug}/1", **fields))


def started(client, path, body=None) -> dict:
    """A task started from the app, once it has finished."""
    client.post(path, body)
    task = finish(client)
    assert task["error"] == ""
    return task


def morning(client):
    """The daily run, which sends nothing."""
    started(client, "/api/run", {"notify": False})


def test_a_check_fetches_only_the_company_career_pages(client):
    task = started(client, "/api/watch")
    assert task["name"] == "Check for new jobs"
    assert task["lines"][:2] == ["Fetching from 1 source", "Fetched lever, 1 of 1"]
    assert [row["source"] for row in task["result"]["sources"]] == ["lever"]


def test_a_check_with_nothing_to_watch_says_so(client, home):
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("alerts:\n  sources: [greenhouse]\n")
    client.post("/api/watch")
    assert finish(client)["error"] == (
        "Nothing to watch: none of the sources in alerts.sources is on. See 'hirejutsu sources'."
    )


class Down(Source):
    name = "lever"

    def fetch(self):
        raise RuntimeError("the board is down")


def test_a_check_where_every_source_fails_says_so(client, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"lever": Down})
    result = started(client, "/api/watch")["result"]
    assert result["summary"] == "No source could be fetched."
    assert [row["problem"] for row in result["sources"]] == ["RuntimeError: the board is down"]


def test_a_check_says_when_nothing_is_new(client):
    post("Acme", 3)
    morning(client)
    result = started(client, "/api/watch")["result"]
    assert (result["summary"], result["picks"]) == ("No new jobs.", [])


def test_a_check_says_when_no_new_job_is_good_enough(client):
    post("Acme", 5)
    post("Beta", 4)
    morning(client)
    post("Gamma", 1)
    assert started(client, "/api/watch")["result"]["summary"] == "No new matches in 1 new job."


def test_a_check_adds_new_matches_to_todays_picks(client, home):
    post("Acme", 3)
    post("Beta", 2)
    morning(client)
    post("Gamma", 5, location="Bengaluru")
    post("Delta", 4)
    task = started(client, "/api/watch")
    result = task["result"]
    assert result["summary"] == "Added to today's picks as #3 to #4."
    assert [(pick["number"], pick["company"]) for pick in result["picks"]] == [(3, "Gamma"), (4, "Delta")]
    report = home / "reports" / f"{date.today().isoformat()}.md"
    assert str(report) in result["files"]
    assert "## 4. Backend Engineer at Delta" in report.read_text(encoding="utf-8")
    assert task["lines"][-2:] == ["Looking for new matches", "Writing the reports"]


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


def test_a_check_sends_the_new_matches(client, posts):
    post("Acme", 3)
    post("Beta", 2)
    morning(client)
    post("Gamma", 5)
    task = started(client, "/api/watch")
    assert task["result"]["sent"] == [{"channel": "Discord", "error": ""}]
    assert len(posts) == 1 and posts[0].startswith("hirejutsu: new match\n\nNew match: Backend Engineer at Gamma")
    assert task["lines"][-1] == "Sending the new matches"


def test_a_check_sends_nothing_when_asked_not_to(client, posts):
    post("Gamma", 5)
    result = started(client, "/api/watch", {"notify": False})["result"]
    assert (result["summary"], result["sent"], posts) == ("Added to today's picks as #1.", [], [])
