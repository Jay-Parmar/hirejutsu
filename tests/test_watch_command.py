import sys
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import http, sources
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.store import Store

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


def post(company, skills, **kwargs):
    """Post a job at company on Lever that mentions the first few of SKILLS, two hours ago."""
    fields = {"description": " ".join(SKILLS[:skills]), "posted_at": datetime.now(timezone.utc) - timedelta(hours=2)}
    fields.update(kwargs)
    slug = company.lower()
    Lever.jobs.append(Job("lever", slug, "Backend Engineer", company, f"https://jobs.lever.co/{slug}/1", **fields))


@pytest.fixture
def posts(monkeypatch):
    """Keep each message the HTTP client would post instead of sending it."""
    sent = []

    def keep(self, url, json=None, data=None, headers=None):
        sent.append(json["content"])
        return ""

    monkeypatch.setattr(http.Client, "post", keep)
    monkeypatch.setenv("HIREJUTSU_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/1/abc")
    return sent


def with_discord(home):
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("notify:\n  discord:\n    enabled: true\n")


def hj(home, *args) -> int:
    return main(["--home", str(home), *args])


def morning(home, capsys):
    """The daily run, without its output."""
    hj(home, "run", "--no-notify")
    capsys.readouterr()


def test_watch_fetches_only_the_company_career_pages(home):
    assert hj(home, "watch") == 0
    with Store(home / "hirejutsu.db") as store:
        assert [row["source"] for row in store.last_fetches()] == ["lever"]


def test_watch_prints_one_line_when_nothing_is_new(home, capsys):
    post("Acme", 3)
    morning(home, capsys)
    assert hj(home, "watch") == 0
    assert capsys.readouterr().out.splitlines() == ["No new jobs."]


def test_watch_prints_one_line_when_no_new_job_is_good_enough(home, capsys):
    post("Acme", 5)
    post("Beta", 4)
    morning(home, capsys)
    post("Gamma", 1)
    assert hj(home, "watch") == 0
    assert capsys.readouterr().out.splitlines() == ["No new matches in 1 new job."]


def test_watch_shows_a_new_match_and_adds_it_to_todays_picks(home, capsys):
    post("Acme", 3)
    post("Beta", 2)
    morning(home, capsys)
    post("Gamma", 5, location="Bengaluru")
    assert hj(home, "watch") == 0
    out = capsys.readouterr().out
    assert "New match: Backend Engineer at Gamma, Bengaluru, posted 2 hours ago" in out
    assert "https://jobs.lever.co/gamma/1" in out
    assert "Added to today's picks as #3." in out
    hj(home, "today")
    assert "3. https://jobs.lever.co/gamma/1 via lever" in capsys.readouterr().out


def test_watch_adds_new_matches_to_the_days_report(home, capsys):
    post("Acme", 3)
    post("Beta", 2)
    morning(home, capsys)
    post("Gamma", 5)
    post("Delta", 4)
    assert hj(home, "watch") == 0
    assert "Added to today's picks as #3 to #4." in capsys.readouterr().out
    report = (home / "reports" / f"{date.today().isoformat()}.md").read_text(encoding="utf-8")
    assert [line for line in report.splitlines() if line.startswith("## ")] == [
        "## Today",
        "## 1. Backend Engineer at Acme",
        "## 2. Backend Engineer at Beta",
        "## 3. Backend Engineer at Gamma",
        "## 4. Backend Engineer at Delta",
    ]


def test_watch_sends_new_matches_to_the_notify_channels(home, posts, capsys):
    with_discord(home)
    post("Acme", 3)
    post("Beta", 2)
    morning(home, capsys)
    post("Gamma", 5, location="Bengaluru")
    assert hj(home, "watch") == 0
    assert "discord: sent" in capsys.readouterr().out
    assert posts == [
        "hirejutsu: new match\n\n"
        "New match: Backend Engineer at Gamma, Bengaluru, posted 2 hours ago\nhttps://jobs.lever.co/gamma/1"
    ]


def test_watch_without_channels_only_prints(home, posts, capsys):
    post("Gamma", 5)
    assert hj(home, "watch") == 0
    assert "New match: Backend Engineer at Gamma" in capsys.readouterr().out
    assert posts == []


def test_watch_sends_nothing_when_nothing_is_new(home, posts, capsys):
    with_discord(home)
    post("Acme", 3)
    morning(home, capsys)
    assert hj(home, "watch") == 0
    assert posts == []


def test_watch_without_a_source_to_watch(home, capsys):
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("sources:\n  lever: false\n")
    assert hj(home, "watch") == 1
    assert "none of the sources in alerts.sources is on" in capsys.readouterr().out


def test_watch_shows_the_errors_when_every_source_fails(home, monkeypatch, capsys):
    def fail(self):
        raise RuntimeError("site is down")

    monkeypatch.setattr(Lever, "fetch", fail)
    assert hj(home, "watch") == 1
    assert "site is down" in capsys.readouterr().out


def test_watch_with_a_bad_report_format_fails_before_fetching(home, capsys):
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("report:\n  formats: [pdf]\n")
    post("Gamma", 5)
    assert hj(home, "watch") == 2
    assert "Unknown report format: pdf" in capsys.readouterr().out
    with Store(home / "hirejutsu.db") as store:
        assert store.find_jobs() == []


def test_watch_log_goes_to_the_days_log(home, monkeypatch):
    # No stdout or stderr, like pythonw.exe started by the Task Scheduler.
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert hj(home, "watch", "--log") == 0
    sys.stdout.close()
    assert "No new jobs." in (home / "logs" / f"run-{date.today().isoformat()}.log").read_text(encoding="utf-8")


def test_watch_names_tracked_jobs_that_were_taken_down(home, monkeypatch, capsys):
    post("Acme", 3)
    morning(home, capsys)
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
    # Acme's board now lists only another job.
    monkeypatch.setattr(Lever, "jobs", [])
    monkeypatch.setattr(Lever, "listings", {"Acme": {"lever:other"}}, raising=False)
    assert hj(home, "watch") == 0
    assert "Taken down: Backend Engineer at Acme (applied today)" in capsys.readouterr().out


def test_watch_keeps_the_today_part_in_the_days_report(home, capsys):
    post("Acme", 3)
    post("Beta", 2)
    morning(home, capsys)
    post("Gamma", 5, location="Bengaluru")
    assert hj(home, "watch") == 0
    report = (home / "reports" / f"{date.today().isoformat()}.md").read_text(encoding="utf-8")
    assert "## Today\n\n- Apply to 3 picks" in report
