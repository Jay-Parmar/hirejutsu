from datetime import datetime, timedelta, timezone

import pytest
from fakes import fixture

from hirejutsu.cli import main
from hirejutsu.commands import report as report_command
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1")
RAZORPAY = Job("lever", "2", "Platform Engineer", "Razorpay", "https://jobs.lever.co/razorpay/2")
GLOBEX = Job("lever", "3", "Data Engineer", "Globex", "https://jobs.lever.co/globex/3")


@pytest.fixture
def home(tmp_path):
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\n", encoding="utf-8")
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME, RAZORPAY, GLOBEX], days_ago(60))
    return tmp_path


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(report_command, "open_url", urls.append)
    return urls


def days_ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


def today():
    return datetime.now().astimezone().date()


def run(home, *args):
    return main(["--home", str(home), "followups", *args])


def saved(home, suffix="md"):
    return (home / "reports" / f"todo-{today().isoformat()}.{suffix}").read_text(encoding="utf-8")


def notes(home, job_id):
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id)]


def test_followups_lists_what_to_do_today(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(today(), [Match(store.get_job(2), 0.5)])
        store.set_status(1, "applied", at=days_ago(15))
        store.add_note(1, "Emailed jobs@acme.com", at=days_ago(15))
    assert run(home) == 0
    out = capsys.readouterr().out
    assert "Apply\n#1 Platform Engineer at Razorpay  https://jobs.lever.co/razorpay/2" in out
    assert "Ask for a referral\nPriya Sharma for Platform Engineer at Razorpay (id 2)" in out
    assert "Follow up\nBackend Engineer at Acme (id 1): Applied on " in out
    assert f"todo-{today().isoformat()}.html" in out
    text = saved(home)
    assert "### Backend Engineer at Acme\n" in text
    assert "Thanks,\nAsha Rao" in text
    assert "hirejutsu followups done 1" in saved(home, "html")


def test_followups_with_nothing_to_do(home, capsys):
    assert run(home) == 0
    assert "Nothing to do today." in capsys.readouterr().out
    assert "Nothing to do today." in saved(home)


def test_an_application_left_without_an_answer_goes_to_no_reply(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(3, "applied", at=days_ago(40))
    assert run(home) == 0
    assert "No reply\nData Engineer at Globex (id 3)" in capsys.readouterr().out
    assert notes(home, 3) == ["", "No reply after 21 days"]


def test_a_plain_application_gets_an_email_to_the_address_outreach_found(home):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied", at=days_ago(15))
    (home / "reports").mkdir()
    (home / "reports" / "outreach-2026-11-01.md").write_text(
        "## 1. Backend Engineer at Acme\nhttps://acme.com/jobs/1 | via Greenhouse career pages | id 1\n\n"
        "Who to write to:\n- jobs@acme.com (stated): job post\n", encoding="utf-8")
    assert run(home) == 0
    assert "or write to jobs@acme.com." in saved(home)


def test_a_missing_name_for_the_sign_off_is_pointed_out(home, capsys):
    (home / "applicant.yaml").unlink()
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Emailed jobs@acme.com", at=days_ago(15))
    assert run(home) == 0
    assert "hirejutsu applicant --edit" in capsys.readouterr().out


def test_open_shows_the_html_page(home, opened):
    assert run(home, "--open") == 0
    assert opened == [(home / "reports" / f"todo-{today().isoformat()}.html").as_uri()]


def test_done_notes_that_you_followed_up(home, capsys):
    assert run(home, "done", "1") == 0
    assert "Noted that you followed up on job 1: Backend Engineer at Acme" in capsys.readouterr().out
    assert notes(home, 1) == ["Followed up"]
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"


def test_done_takes_todays_pick_numbers(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(today(), [Match(store.get_job(3), 0.5), Match(store.get_job(1), 0.5)])
    assert run(home, "done", "-t", "2") == 0
    assert notes(home, 1) == ["Followed up"]


def test_done_for_an_unknown_job(home, capsys):
    assert run(home, "done", "99") == 1
    assert "No job with id 99" in capsys.readouterr().out


def test_a_follow_up_once_done_leaves_the_list(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied", at=days_ago(15))
    assert run(home, "done", "1") == 0
    assert run(home) == 0
    assert "Nothing to do today." in capsys.readouterr().out


def test_todo_is_short_for_followups(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied", at=days_ago(15))
    assert main(["--home", str(home), "todo"]) == 0
    assert "Backend Engineer at Acme (id 1)" in capsys.readouterr().out
    assert main(["--home", str(home), "todo", "done", "1"]) == 0
    assert notes(home, 1)[-1] == "Followed up"


def test_saved_commands_and_cli_target_only_the_selected_contact(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied", at=days_ago(12))
        store.add_note(1, "Emailed first@example.org, second@example.org", at=days_ago(12))
    assert run(home, "done", "1") == 2
    assert "Choose one --step" in capsys.readouterr().out
    assert run(home) == 0
    assert run(home, "list", "1") == 0
    out = capsys.readouterr().out
    for key in ("1.0.1", "2.0.0", "2.1.0"):
        assert f"--step {key}" in out
        assert f"hirejutsu followups done 1 --step {key}" in saved(home)
        assert f"hirejutsu followups done 1 --step {key}" in saved(home, "html")
    assert run(home, "done", "1", "--step", "2.1.0") == 0
    assert run(home, "done", "1", "--step", "2.1.0") == 2
    assert run(home, "reply", "1", "--step", "2.0.0") == 0
    until = (today() + timedelta(days=20)).isoformat()
    assert run(home, "snooze", "1", "--step", "1.0.1", "--until", until) == 0
    assert notes(home, 1)[-3:] == [
        "Followed up with second@example.org", "Reply from first@example.org", f"Snoozed the hiring team until {until}",
    ]
    capsys.readouterr()
    assert run(home, "list", "1") == 0
    out = capsys.readouterr().out
    assert "first@example.org" not in out
    assert "Waiting for reply" in out
    assert f"Snoozed to {until}" in out


def test_cli_rejects_one_step_for_several_jobs(home):
    assert run(home, "done", "1", "2", "--step", "1.0.0") == 2
    assert notes(home, 1) == notes(home, 2) == []
