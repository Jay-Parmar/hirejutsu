from datetime import datetime, timezone

import pytest
from fakes import FakeClient, board_config, fixture

from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.companies import Company, detect
from hirejutsu.sources.darwinbox import Darwinbox

API = "https://atherenergy.darwinbox.in/ms/candidateapi/job/alljobs"
ATHER = Company("darwinbox", "atherenergy", "Ather Energy")


def source(tmp_path, answer):
    config = board_config(tmp_path, "darwinbox", {"atherenergy": "Ather Energy"}, search={"max_age_days": 100000})
    return Darwinbox(config, FakeClient({API: answer}))


def test_jobs_are_mapped(tmp_path):
    first, second = source(tmp_path, fixture("darwinbox.json")).board_jobs(ATHER)
    assert first.source == "darwinbox"
    assert first.external_id == "a6abe35311d300"
    assert first.title == "Software Engineer- FS"
    assert first.company == "Ather Energy"
    assert first.url == "https://atherenergy.darwinbox.in/ms/candidatev2/main/careers/jobDetails/a6abe35311d300"
    assert first.location == "Bengaluru, Karnataka, India"
    assert first.remote is False
    assert first.description.startswith("Role: Software Engineer - FS\nLocation: IBC Knowledge Park, Bengaluru")
    assert first.posted_at == datetime(2026, 10, 12, 18, 30, tzinfo=timezone.utc)
    assert first.employment_type == "Permanent"
    assert first.department == "Software Engineering"
    assert first.tags == ["Software Development Engineering (High Tech) (SISD)"]
    assert (first.salary_min, first.salary_max, first.salary_currency) == (None, None, "")
    assert second.title == "Senior Application Developer - Android Applications"


def test_the_years_asked_end_the_description(tmp_path):
    job = source(tmp_path, fixture("darwinbox.json")).board_jobs(ATHER)[0]
    assert job.description.endswith("shape the Ather journey.\nExperience: 3 - 5 Years")


def test_remote_jobs_and_pay(tmp_path):
    data = fixture("darwinbox.json")
    data["data"][0].update(is_remote=1, salary_min="1800000", salary_max="2600000", salary_currency="INR")
    job = source(tmp_path, data).board_jobs(ATHER)[0]
    assert job.remote is True
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (1800000, 2600000, "INR", "year")


def test_big_boards_are_read_a_page_at_a_time(tmp_path):
    item = fixture("darwinbox.json")["data"][0]

    def answer(payload):
        start = (payload["page"] - 1) * payload["limit"]
        ids = range(start, min(start + payload["limit"], 130))
        return {"status": "success", "data": [{**item, "id": f"job{n}"} for n in ids], "job_counts": 130}

    jobs = source(tmp_path, answer).board_jobs(ATHER)
    assert len(jobs) == 130
    assert jobs[-1].external_id == "job129"


def test_probe_asks_only_for_the_count(tmp_path):
    client = FakeClient({API: fixture("darwinbox.json")})
    config = board_config(tmp_path, "darwinbox", {"atherenergy": "Ather Energy"})
    assert Darwinbox(config, client).probe(ATHER) == (2, "")
    assert client.calls[0][3] == {"page": 1, "limit": 1}


def test_fetch_reads_the_boards_in_the_company_list(tmp_path):
    jobs = source(tmp_path, fixture("darwinbox.json")).fetch()
    assert [job.external_id for job in jobs] == ["a6abe35311d300", "a6a82e6ef896a9"]


def test_darwinbox_boards_list_every_job():
    assert Darwinbox.complete


@pytest.mark.parametrize("url", [
    "https://atherenergy.darwinbox.in/ms/candidatev2/main/careers/allJobs",
    "https://atherenergy.darwinbox.in/ms/candidatev2/main/careers/jobDetails/a6abe35311d300",
    "https://atherenergy.darwinbox.in/ms/candidate/careers",
])
def test_careers_links_name_the_board(url):
    assert detect(url) == ("darwinbox", "atherenergy")


def test_a_board_is_added_from_its_careers_page(tmp_path, monkeypatch, capsys):
    client = FakeClient({API: fixture("darwinbox.json")})
    monkeypatch.setattr(App, "client", property(lambda app: client))
    url = "https://atherenergy.darwinbox.in/ms/candidatev2/main/careers/allJobs"
    assert main(["--home", str(tmp_path), "companies", "add", url, "--name", "Ather Energy"]) == 0
    assert "Added Ather Energy (darwinbox:atherenergy) with 2 open jobs" in capsys.readouterr().out


def test_boards_on_darwinbox_com_are_named_by_their_host(tmp_path):
    api = "https://visteon-panorama.darwinbox.com/ms/candidateapi/job/alljobs"
    config = board_config(tmp_path, "darwinbox", {"visteon-panorama.darwinbox.com": "Visteon"})
    source = Darwinbox(config, FakeClient({api: fixture("darwinbox.json")}))
    job = source.board_jobs(Company("darwinbox", "visteon-panorama.darwinbox.com", "Visteon"))[0]
    assert job.url == "https://visteon-panorama.darwinbox.com/ms/candidatev2/main/careers/jobDetails/a6abe35311d300"
    url = "https://visteon-panorama.darwinbox.com/ms/candidatev2/main/careers/allJobs"
    assert detect(url) == ("darwinbox", "visteon-panorama.darwinbox.com")


def test_a_group_company_board_asks_for_its_company(tmp_path):
    api = "https://godigit.darwinbox.in/ms/candidateapi/job/alljobs"
    client = FakeClient({api: fixture("darwinbox.json")})
    source = Darwinbox(board_config(tmp_path, "darwinbox", {"godigit/a651fdd75445d1": "Digit"}), client)
    job = source.board_jobs(Company("darwinbox", "godigit/a651fdd75445d1", "Digit"))[0]
    assert client.calls[0][3] == {"page": 1, "limit": 100, "companyId": "a651fdd75445d1"}
    assert job.url == "https://godigit.darwinbox.in/ms/candidatev2/a651fdd75445d1/careers/jobDetails/a6abe35311d300"


@pytest.mark.parametrize("url, board", [
    ("https://godigit.darwinbox.in/ms/candidatev2/a651fdd75445d1/careers/home", "godigit/a651fdd75445d1"),
    ("https://upgrad.darwinbox.in/ms/candidate/main/careers", "upgrad"),
])
def test_group_company_links_name_the_company(url, board):
    assert detect(url) == ("darwinbox", board)
