from datetime import datetime, timezone

import pytest
from fakes import FakeClient, board_config, fixture

from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.companies import Company, detect
from hirejutsu.sources.keka import Keka

JOBS = "https://jupiter.keka.com/careers/api/jobs/default/active"
JUPITER = Company("keka", "jupiter", "Jupiter")


def source(tmp_path, jobs):
    config = board_config(tmp_path, "keka", {"jupiter": "Jupiter"}, search={"max_age_days": 100000})
    return Keka(config, FakeClient({JOBS: jobs}))


def test_jobs_are_mapped(tmp_path):
    first, second = source(tmp_path, fixture("keka.json")).board_jobs(JUPITER)
    assert first.source == "keka"
    assert first.external_id == "145340"
    assert first.title == "Security Engineer 3"
    assert first.company == "Jupiter"
    assert first.url == "https://jupiter.keka.com/careers/jobdetails/145340"
    assert first.location == "Bengaluru, India"
    assert first.remote is None
    assert first.description.startswith("About Jupiter\nJupiter was founded in 2019 by Jitendra Gupta")
    assert first.posted_at == datetime(2026, 10, 22, 10, 19, 10, 517000, tzinfo=timezone.utc)
    assert first.employment_type == "Full time"
    assert first.department == "Engineering - Risk Tech"
    assert (first.salary_min, first.salary_max, first.salary_currency, first.salary_period) == (None, None, "", "")
    assert first.tags == []
    assert second.tags == ["SQL", "python", "Transactiion moniitoring", "ML model"]


@pytest.mark.parametrize("asked, line", [
    ("5-6 Years", "Experience: 5-6 Years"),
    ("2-4", "Experience: 2-4 years"),
])
def test_the_years_asked_end_the_description(tmp_path, asked, line):
    jobs = fixture("keka.json")
    jobs[0]["experience"] = asked
    assert source(tmp_path, jobs).board_jobs(JUPITER)[0].description.endswith(f"\n{line}")


def test_pay_when_the_job_shows_it(tmp_path):
    jobs = fixture("keka.json")
    jobs[0]["salaryRange"] = {"minimum": 2000000.0, "maximum": 3000000.0, "currency": "INR", "salaryPeriod": 4}
    job = source(tmp_path, jobs).board_jobs(JUPITER)[0]
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (2000000, 3000000, "INR", "year")


def test_remote_jobs(tmp_path):
    jobs = fixture("keka.json")
    jobs[0]["jobLocations"][0].update(name="Remote", city="", countryName="India")
    job = source(tmp_path, jobs).board_jobs(JUPITER)[0]
    assert job.remote is True
    assert job.location == "India"


def test_fetch_reads_the_boards_in_the_company_list(tmp_path):
    jobs = source(tmp_path, fixture("keka.json")).fetch()
    assert [job.external_id for job in jobs] == ["145340", "127248"]


def test_keka_boards_list_every_job():
    assert Keka.complete


@pytest.mark.parametrize("url", [
    "https://jupiter.keka.com/careers/",
    "https://jupiter.keka.com/careers/jobdetails/145340",
])
def test_careers_links_name_the_board(url):
    assert detect(url) == ("keka", "jupiter")


def test_the_keka_home_page_is_not_a_board():
    assert detect("https://www.keka.com/careers") is None


def test_a_board_is_added_from_its_careers_page(tmp_path, monkeypatch, capsys):
    client = FakeClient({JOBS: fixture("keka.json")})
    monkeypatch.setattr(App, "client", property(lambda app: client))
    url = "https://jupiter.keka.com/careers/"
    assert main(["--home", str(tmp_path), "companies", "add", url, "--name", "Jupiter"]) == 0
    assert "Added Jupiter (keka:jupiter) with 2 open jobs" in capsys.readouterr().out
