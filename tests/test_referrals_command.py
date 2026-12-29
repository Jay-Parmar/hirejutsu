from datetime import date, datetime, timezone

import pytest
from fakes import FakeClient, fixture

from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands import report as report_command
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

DAY = date(2026, 11, 10)
TAVILY = "https://api.tavily.com/search"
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


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(App, "client", property(lambda app: fake))
    return fake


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


def test_closed_picks_keep_referral_history_without_using_the_limit_or_search(home, client, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    client.routes[TAVILY] = fixture("tavily_alumni.json")
    save_picks(home, DAY, RAZORPAY, INITECH)
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Former Contact for a referral")
        store.record_listings("greenhouse", {RAZORPAY.company: set()}, datetime.now(timezone.utc))
    assert run(home, "--day", str(DAY), "-n", "1") == 0
    assert [call[3]["query"].split()[0] for call in client.calls] == ["Initech"]
    text = saved(home, DAY)
    assert "Asked already: Former Contact" in text
    assert "Priya Sharma" not in text
    assert "## 2. Platform Engineer at Initech" in text


def test_skipped_picks_do_not_use_up_the_limit(home, client):
    save_picks(home, DAY, RAZORPAY, INITECH)
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "skipped")
    assert run(home, "--day", str(DAY), "-n", "1") == 0
    assert "Priya Sharma" not in saved(home, DAY)
    assert "## 2. Platform Engineer at Initech" in saved(home, DAY)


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


def notes(home, job_id):
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id)]


def test_asked_notes_who_you_asked_for_a_referral(home, capsys):
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "asked", "1", "Priya Sharma") == 0
    assert ("Noted that you asked Priya Sharma for a referral for job 1: Backend Engineer at Razorpay Software Private "
            "Limited") in capsys.readouterr().out
    assert notes(home, 1) == ["Asked Priya Sharma for a referral"]
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"


def test_asked_takes_todays_pick_numbers_and_a_name_without_quotes(home):
    save_picks(home, datetime.now().astimezone().date(), INITECH, RAZORPAY)
    assert run(home, "asked", "-t", "2", "Priya", "Sharma") == 0
    assert notes(home, 2) == ["Asked Priya Sharma for a referral"]


def test_asked_for_an_unknown_job(home, capsys):
    assert run(home, "asked", "99", "Priya Sharma") == 1
    assert "No job with id 99" in capsys.readouterr().out


def test_people_you_asked_are_not_drafted_again_for_the_job(home, capsys):
    (home / "people.yaml").write_text("- {name: Rahul Verma, company: Razorpay}\n", encoding="utf-8")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "asked", "1", "priya sharma") == 0
    assert run(home, "--day", "2026-11-10") == 0
    assert "Left out 1 person you already asked." in capsys.readouterr().out
    text = saved(home, DAY)
    assert "### Rahul Verma" in text
    assert "### Priya Sharma" not in text
    assert "Asked already: Priya Sharma" in text


def search_with_tavily(home):
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    (home / "applicant.yaml").write_text(
        "first_name: Asha\nlast_name: Rao\nwork:\n"
        "  - {title: SDE 2, company: Initech}\n"
        "  - {title: SDE 1, company: Josh Technology Group, end: 2021-05}\n"
        "education:\n  - {school: Rungta College of Engineering and Technology}\n",
        encoding="utf-8")


def test_the_alumni_search_finds_people_who_went_to_your_school_or_worked_where_you_did(home, client, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    client.routes[TAVILY] = fixture("tavily_alumni.json")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    text = saved(home, DAY)
    assert "### Priya Sharma, SDE 2" in text
    assert ("### Rohan Mehta, Software Engineer\nWent to Rungta College of Engineering and Technology too | "
            "[Profile](https://in.linkedin.com/in/rohan-mehta-5c6d7e)") in text
    assert "Hi Rohan,\n\nLike you, I went to Rungta College of Engineering and Technology.\nI would like" in text
    assert ("### Kavya Iyer\nAlso worked at Josh Technology Group | "
            "[Profile](https://www.linkedin.com/in/kavya-iyer)") in text
    query = client.calls[0][3]["query"]
    assert query == ('Razorpay Software Private Limited "Rungta College of Engineering and Technology" OR '
                     '"Josh Technology Group"')


def test_someone_found_by_the_search_who_you_know_is_listed_once(home, client, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search_with_tavily(home)
    (home / "people.yaml").write_text("- {name: Rohan Mehta, company: Razorpay, how: school friend}\n",
                                      encoding="utf-8")
    client.routes[TAVILY] = fixture("tavily_alumni.json")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    text = saved(home, DAY)
    assert text.count("### Rohan Mehta") == 1
    assert "### Rohan Mehta\nschool friend\n" in text


def test_the_alumni_search_without_its_key_is_skipped(home, client, monkeypatch, capsys):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    search_with_tavily(home)
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    assert "TAVILY_API_KEY is not set" in capsys.readouterr().out
    assert client.calls == []


def test_the_alumni_search_is_off_by_default(home, client, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    assert client.calls == []


def test_the_alumni_search_needs_your_schools_or_past_jobs(home, client, monkeypatch, capsys):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: tavily\n", encoding="utf-8")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 0
    assert "Add your schools and past jobs to applicant.yaml" in capsys.readouterr().out
    assert client.calls == []


def test_an_unknown_search_api_is_an_error(home, client, capsys):
    (home / "config.yaml").write_text("resume: resume.txt\nreferrals:\n  search: bing\n", encoding="utf-8")
    save_picks(home, DAY, RAZORPAY)
    assert run(home, "--day", "2026-11-10") == 2
    assert "Unknown referrals.search 'bing'" in capsys.readouterr().out
