from datetime import datetime, timezone

import pytest
from fakes import FakeClient, board_config, fixture

from hirejutsu.companies import Company
from hirejutsu.sources.keka import Keka

CAREERS = "https://jupiter.keka.com/careers/"
JOBS = "https://jupiter.keka.com/careers/api/embedjobs/default/active/b5279857-cf81-4dde-a215-fc48957ee2b5"
JUPITER = Company("keka", "jupiter", "Jupiter")


def source(tmp_path, jobs, page=None):
    config = board_config(tmp_path, "keka", {"jupiter": "Jupiter"}, search={"max_age_days": 100000})
    return Keka(config, FakeClient({CAREERS: page or fixture("keka_careers.html"), JOBS: jobs}))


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


def test_a_page_without_the_job_list_is_not_a_board(tmp_path):
    with pytest.raises(ValueError):
        source(tmp_path, fixture("keka.json"), page="<html><body>Not found</body></html>").board_jobs(JUPITER)


def test_keka_boards_list_every_job():
    assert Keka.complete
