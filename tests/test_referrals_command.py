from datetime import date, datetime, timezone

import pytest
from fakes import fixture

from hirejutsu.cli import main
from hirejutsu.commands import report as report_command
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

DAY = date(2026, 11, 10)
RAZORPAY = Job("greenhouse", "1", "Backend Engineer", "Razorpay Software Private Limited", "https://razorpay.com/jobs/1")
INITECH = Job("lever", "2", "Platform Engineer", "Initech", "https://jobs.lever.co/initech/2")


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Backend Engineer, Acme, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    return tmp_path


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(report_command, "open_url", urls.append)
    return urls


def save_picks(home, day, *jobs):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        store.record_picks(day, [Match(job, 0.5, ["Skills: Python (1 of 3)"]) for job in store.find_jobs()])


def run(home, *args):
    return main(["--home", str(home), "referrals", *args])


def saved(home, day, suffix="md"):
    return (home / "reports" / f"referrals-{day.isoformat()}.{suffix}").read_text(encoding="utf-8")


def test_referrals_shows_who_you_know_at_todays_picks(home, capsys):
    today = datetime.now().astimezone().date()
    save_picks(home, today, RAZORPAY, INITECH)
    assert run(home) == 0
    out = capsys.readouterr().out
    assert "Priya Sharma" in out
    assert f"referrals-{today.isoformat()}.html" in out
    text = saved(home, today)
    assert "## 1. Backend Engineer at Razorpay Software Private Limited" in text
    assert "### Priya Sharma, SDE 2" in text
    assert "I have 6 years of experience, much of it with Python, which the role asks for." in text
    assert "Thanks,\nAsha Rao" in text
    assert text.endswith("## 2. Platform Engineer at Initech\nhttps://jobs.lever.co/initech/2 | via Lever career pages "
                         "| id 2\n\nNobody you know here.\n")
    assert "Priya Sharma</a>, SDE 2</h3>" in saved(home, today, "html")


def test_referrals_for_a_day_without_picks(home, capsys):
    assert run(home, "--day", "2026-11-10") == 1
    assert "No picks for 2026-11-10" in capsys.readouterr().out


def test_n_limits_the_picks(home):
    save_picks(home, DAY, INITECH, RAZORPAY)
    assert run(home, "--day", "2026-11-10", "-n", "1") == 0
    text = saved(home, DAY)
    assert "Initech" in text
    assert "Razorpay" not in text


def test_open_shows_the_html_page(home, opened):
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10", "--open") == 0
    assert opened == [(home / "reports" / "referrals-2026-11-10.html").as_uri()]


def test_without_contacts_it_says_where_to_save_them(home, capsys):
    (home / "Connections.csv").unlink()
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    assert f"Save your LinkedIn Connections.csv as {home / 'Connections.csv'}" in capsys.readouterr().out
    assert "Nobody you know here." in saved(home, DAY)


def test_a_missing_name_for_the_sign_off_is_pointed_out(home, capsys):
    (home / "applicant.yaml").unlink()
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    assert "hirejutsu applicant --edit" in capsys.readouterr().out


def test_a_mistake_in_people_yaml_is_an_error(home, capsys):
    (home / "people.yaml").write_text("- {name: Anita Rao}\n", encoding="utf-8")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 2
    assert "needs a name and company" in capsys.readouterr().out
