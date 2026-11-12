from datetime import date

import pytest

from hirejutsu import http, sources
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.notify import picks_message
from hirejutsu.sources import Source


class Demo(Source):
    """Lists jobs 0 to count - 1, so a test can post more jobs between two runs."""

    name = "demo"
    count = 2

    def fetch(self):
        return [
            Job("demo", str(n), f"Python Engineer {n}", f"Company {n}", f"https://x/{n}", description="python")
            for n in range(self.count)
        ]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    config = "resume: resume.txt\nprofile:\n  skills: [python]\nranking:\n  top: 2\n"
    (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
    return tmp_path


@pytest.fixture
def posts(monkeypatch):
    """Discord turned on, keeping each message the HTTP client would post instead of sending it."""
    sent = []

    def post(self, url, json=None, data=None, headers=None):
        sent.append(json["content"])
        return ""

    monkeypatch.setattr(http.Client, "post", post)
    monkeypatch.setenv("HIREJUTSU_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/1/abc")
    return sent


def with_discord(home):
    with (home / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("notify:\n  discord:\n    enabled: true\n")


def run(home) -> int:
    return main(["--home", str(home), "run"])


def report_titles(home) -> list[str]:
    text = (home / "reports" / f"{date.today().isoformat()}.md").read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line.startswith("## ")]


def test_the_first_run_of_the_day_keeps_nothing(home, capsys):
    assert run(home) == 0
    assert "Kept" not in capsys.readouterr().out


def test_a_second_run_keeps_the_earlier_picks_and_shows_the_whole_day(home, monkeypatch, capsys):
    run(home)
    monkeypatch.setattr(Demo, "count", 4)
    capsys.readouterr()
    assert run(home) == 0
    out = capsys.readouterr().out
    assert "Kept 2 picks from earlier today, added 2." in out
    assert "1. https://x/0 via demo" in out
    assert "4. https://x/3 via demo" in out
    assert report_titles(home) == [
        "## Today",
        "## 1. Python Engineer 0 at Company 0",
        "## 2. Python Engineer 1 at Company 1",
        "## 3. Python Engineer 2 at Company 2",
        "## 4. Python Engineer 3 at Company 3",
    ]


def test_a_second_run_with_nothing_new_still_shows_the_day(home, capsys):
    run(home)
    capsys.readouterr()
    assert run(home) == 0
    out = capsys.readouterr().out
    assert "Kept 2 picks from earlier today, added 0." in out
    assert "2. https://x/1 via demo" in out


def test_a_second_run_sends_only_the_new_picks_with_their_numbers(home, monkeypatch, posts):
    with_discord(home)
    run(home)
    monkeypatch.setattr(Demo, "count", 4)
    run(home)
    assert len(posts) == 2
    assert posts[1].startswith("hirejutsu: 2 more picks for ")
    assert "3. Python Engineer 2 at Company 2" in posts[1]
    assert "4. Python Engineer 3 at Company 3" in posts[1]
    assert "Python Engineer 0" not in posts[1]


def test_a_second_run_without_new_picks_sends_nothing(home, posts):
    with_discord(home)
    run(home)
    run(home)
    assert len(posts) == 1


def test_added_picks_keep_their_numbers_in_the_email():
    match = Match(Job("demo", "1", "Python Engineer", "Acme", "https://x/1"), 0.5)
    message = picks_message([match], date(2026, 10, 17), [], first=3)
    assert message.subject == "hirejutsu: 1 more pick for 2026-10-17"
    assert '<ol start="3">' in message.html
