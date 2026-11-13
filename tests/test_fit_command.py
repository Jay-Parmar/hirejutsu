import re
from datetime import datetime, timezone

import pytest

from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

RESUME = "Asha Rao\nBackend Engineer, Acme, 2019 - 2025\n- Built payment APIs in Python on AWS\nSkills: Python, PostgreSQL\n"
DESCRIPTION = (
    "We build payment services.\nRequirements:\n- 5+ years with Python and Kubernetes\n- PostgreSQL\n"
    "Nice to have:\n- Rust\n"
)


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  titles: [Backend Engineer]\n", encoding="utf-8")
    jobs = [
        Job("demo", "1", "Senior Backend Engineer", "Globex", "https://x/1", description=DESCRIPTION),
        Job("demo", "2", "Office Manager", "Initech", "https://x/2", description="Run the office and greet visitors."),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
    return tmp_path


def fit(home, *args):
    return main(["--home", str(home), "fit", *args])


def test_fit_shows_the_line_of_your_resume_that_shows_each_skill(home, capsys):
    assert fit(home, "1") == 0
    out = capsys.readouterr().out
    assert "Senior Backend Engineer at Globex (id 1)" in out
    assert "Skills your resume shows\n  Python: Built payment APIs in Python on AWS\n" in out
    assert "  PostgreSQL: Skills: Python, PostgreSQL\n" in out


def test_fit_lists_what_the_job_asks_for_that_your_resume_doesnt_show(home, capsys):
    assert fit(home, "1") == 0
    out = capsys.readouterr().out
    assert "The job asks for these and your resume doesn't show them\n  Kubernetes (required)\n  Rust (nice to have)\n" in out


def test_fit_gives_how_well_your_resume_fits(home, capsys):
    fit(home, "1")
    assert re.search(r"\nResume: resume.txt, fit \d\.\d\d\n", capsys.readouterr().out)


def test_fit_names_the_resume_version_that_fits_best(home, capsys):
    (home / "data.txt").write_text("Data Engineer\nSpark and SQL", encoding="utf-8")
    (home / "platform.txt").write_text("Python, Kubernetes and PostgreSQL on AWS", encoding="utf-8")
    (home / "config.yaml").write_text("resume: resume.txt\nresumes: [data.txt, platform.txt]\n", encoding="utf-8")
    assert fit(home, "1") == 0
    out = capsys.readouterr().out
    assert re.search(r"\nBest resume: platform.txt, fit \d\.\d\d \(resume.txt \d\.\d\d, data.txt \d\.\d\d\)\n", out)
    assert "  Kubernetes: Python, Kubernetes and PostgreSQL on AWS\n" in out


def test_fit_gives_the_years_the_job_asks_and_yours(home, capsys):
    fit(home, "1")
    fit(home, "2")
    out = capsys.readouterr().out
    assert "Years: the job asks 5+, you have 6\n" in out
    assert "Years: the job doesn't say, you have 6\n" in out


def test_fit_compares_the_title_with_your_target_titles(home, capsys):
    fit(home, "1")
    fit(home, "2")
    out = capsys.readouterr().out
    assert "Title: close to your target titles (Backend Engineer)\n" in out
    assert "Title: not close to your target titles (Backend Engineer)\n" in out


def test_fit_says_when_the_job_names_no_skills(home, capsys):
    assert fit(home, "2") == 0
    assert "No skills found in the job." in capsys.readouterr().out


def test_fit_takes_todays_pick_numbers(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(2), 0.5), Match(store.get_job(1), 0.4)])
    assert fit(home, "-t", "2") == 0
    assert "Senior Backend Engineer at Globex (id 1)" in capsys.readouterr().out


def test_fit_of_an_unknown_job(home, capsys):
    assert fit(home, "99") == 2
    assert "No job with id 99" in capsys.readouterr().out
