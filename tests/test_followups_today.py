from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu import http, sources
from hirejutsu.cli import main
from hirejutsu.config import Config
from hirejutsu.models import Job, Match
from hirejutsu.notify import picks_message
from hirejutsu.report import html_page, markdown, write_reports
from hirejutsu.sources import Source
from hirejutsu.store import Store

DAY = date(2026, 11, 12)
PICK = Match(Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", id=12), 0.5)
TODO = [
    "Apply to 1 pick: #1", "Follow up on 1 job: Data Engineer at Globex", "Run hirejutsu followups for the full list.",
]


def test_the_report_starts_with_the_today_part():
    assert markdown([PICK], DAY, TODO).startswith(
        "# Job picks for 2026-11-12\n\n"
        "## Today\n\n"
        "- Apply to 1 pick: #1\n"
        "- Follow up on 1 job: Data Engineer at Globex\n"
        "- Run hirejutsu followups for the full list.\n\n"
        "## 1. Backend Engineer at Acme\n"
    )


def test_the_report_has_no_today_part_with_nothing_to_do():
    assert markdown([PICK], DAY, []) == markdown([PICK], DAY)
    assert "## Today" not in markdown([PICK], DAY)


def test_the_html_report_shows_the_today_part_above_the_picks():
    page = html_page([PICK], DAY, TODO)
    assert ('<section class="today"><h2>Today</h2><ul><li>Apply to 1 pick: #1</li>'
            "<li>Follow up on 1 job: Data Engineer at Globex</li>"
            "<li>Run hirejutsu followups for the full list.</li></ul></section>") in page
    assert page.index('<section class="today">') < page.index('<ol class="picks">')


def test_the_html_report_escapes_the_today_part():
    page = html_page([PICK], DAY, ["Follow up on 1 job: <b>R&D</b> at Acme"])
    assert "Follow up on 1 job: &lt;b&gt;R&amp;D&lt;/b&gt; at Acme" in page


def test_the_html_report_has_no_today_part_with_nothing_to_do():
    assert html_page([PICK], DAY, []) == html_page([PICK], DAY)
    assert '<section class="today">' not in html_page([PICK], DAY)


def test_the_message_starts_with_the_today_part():
    message = picks_message([PICK], DAY, [], todo=TODO)
    assert message.text.startswith(
        "Today:\n"
        "Apply to 1 pick: #1\n"
        "Follow up on 1 job: Data Engineer at Globex\n"
        "Run hirejutsu followups for the full list.\n\n"
        "1. Backend Engineer at Acme\n"
    )
    assert ('<p style="font-weight:bold">Today</p><ul><li>Apply to 1 pick: #1</li>'
            "<li>Follow up on 1 job: Data Engineer at Globex</li>") in message.html
    assert message.html.index("Today") < message.html.index("Backend Engineer")


def test_the_message_escapes_the_today_part():
    message = picks_message([PICK], DAY, [], todo=["Follow up on 1 job: <b>R&D</b> at Acme"])
    assert "&lt;b&gt;R&amp;D&lt;/b&gt;" in message.html


def test_the_message_has_no_today_part_with_nothing_to_do():
    message = picks_message([PICK], DAY, [], todo=[])
    assert message.text.startswith("1. Backend Engineer at Acme")
    assert "Today" not in message.html


def test_the_saved_report_files_start_with_what_to_do_today(tmp_path):
    md, page = write_reports([PICK], Config({}, tmp_path), DAY, TODO)
    assert md.read_text(encoding="utf-8").startswith(
        "# Job picks for 2026-11-12\n\n## Today\n\n- Apply to 1 pick: #1\n")
    assert '<section class="today">' in page.read_text(encoding="utf-8")


class Demo(Source):
    name = "demo"

    def fetch(self):
        return [Job("demo", "1", "Python Engineer", "Acme", "https://x/1", description="python")]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A data folder whose only source is Demo, with Discord turned on."""
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setenv("HIREJUTSU_DISCORD_WEBHOOK", "https://discord.com/api/webhooks/1/abc")
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  skills: [python]\n"
                                          "notify:\n  discord:\n    enabled: true\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def posts(monkeypatch):
    """Keep what the HTTP client would post instead of sending it."""
    sent = []

    def post(self, url, json=None, data=None, headers=None):
        sent.append(json)
        return ""

    monkeypatch.setattr(http.Client, "post", post)
    return sent


def test_run_starts_the_report_and_the_message_with_what_to_do_today(home, posts):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", "old", "Go Developer", "Globex", "https://x/old")], now)
        store.set_status(1, "applied", at=now - timedelta(days=15))
    assert main(["--home", str(home), "run"]) == 0
    today = datetime.now().astimezone().date()
    report = (home / "reports" / f"{today.isoformat()}.md").read_text(encoding="utf-8")
    assert "## Today\n\n- Apply to 1 pick: #1\n- Follow up on 1 job: Go Developer at Globex\n" in report
    assert "Today:\nApply to 1 pick: #1\nFollow up on 1 job: Go Developer at Globex\n" in posts[0]["content"]


def test_a_mistake_in_people_yaml_does_not_stop_the_run(home, posts):
    (home / "people.yaml").write_text("- {name: Anita Rao}\n", encoding="utf-8")
    assert main(["--home", str(home), "run"]) == 0
    assert "Apply to 1 pick: #1" in posts[0]["content"]


def test_rebuilding_todays_report_keeps_the_today_part(home, posts):
    assert main(["--home", str(home), "run", "--no-notify"]) == 0
    assert main(["--home", str(home), "report"]) == 0
    today = datetime.now().astimezone().date()
    report = (home / "reports" / f"{today.isoformat()}.md").read_text(encoding="utf-8")
    assert "## Today\n\n- Apply to 1 pick: #1\n" in report


def test_sending_todays_picks_again_keeps_the_today_part(home, posts):
    assert main(["--home", str(home), "run", "--no-notify"]) == 0
    assert main(["--home", str(home), "notify"]) == 0
    assert "Today:\nApply to 1 pick: #1\n" in posts[0]["content"]
