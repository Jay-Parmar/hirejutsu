"""The prep pack from the Job screen: written as hirejutsu prep writes it, and opened in your own browser."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.interviews import schedule
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import prep
from uiclient import AppClient

RESUME = (
    "Asha Rao\nBackend Engineer, Globex, 2019 - 2025\n- Built payment APIs in Python on AWS\n"
    "Skills: Python, PostgreSQL\n"
)
DESCRIPTION = (
    "We build payment services at scale.\nRequirements:\n- 5+ years with Python and Kubernetes\n- PostgreSQL\n"
    "Nice to have:\n- Rust\n"
)
BANK = """
work:
  - title: Senior Engineer
    company: Globex
    start: 2021-04
    bullets:
      - Built payment APIs in Python and Django.
      - text: Cut report times by 40% with a read replica.
        tags: [PostgreSQL]
"""
ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://boards.greenhouse.io/acme/jobs/1", "Bengaluru",
           description=DESCRIPTION)


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\ncompanies:\n  builtin: false\n", encoding="utf-8")
    (tmp_path / "resume.yaml").write_text(BANK, encoding="utf-8")
    (tmp_path / "people.yaml").write_text("- {name: Priya Sharma, company: Acme, position: SDE 2}\n", encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME], datetime.now(timezone.utc) - timedelta(days=10))
        store.set_status(1, "interview", "call on Tuesday")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


@pytest.fixture
def opened(monkeypatch):
    """The pages the app opened in your own browser. No test opens one for real."""
    urls = []
    monkeypatch.setattr(prep, "open_url", urls.append)
    return urls


def today() -> str:
    return datetime.now().astimezone().date().isoformat()


def test_preview_uses_the_actual_resume_without_writing_files_or_opening_a_browser(client, home, opened):
    with Store(home / "hirejutsu.db") as store:
        schedule(store, 1, "Architecture", datetime.now(timezone.utc) + timedelta(days=1), "Meeting code")
    response = client.get("/api/jobs/1/practice")
    session = response["sessions"][0]
    assert session["name"] == "Architecture"
    assert "data flow" in session["questions"][0]
    assert "Meeting code" not in str(response)
    assert response["examples"][0] == ["Python", "Built payment APIs in Python on AWS"]
    assert "Kubernetes" in response["gaps"]
    assert not (home / "reports").exists() and not opened
    (home / "resume.txt").unlink()
    response = client.get("/api/jobs/1/practice")
    assert response["basis"] == "unavailable"
    assert response["examples"] == [] and response["gaps"] == []
    assert response["sessions"][0]["name"] == "Architecture"


def test_the_pack_is_written_and_opened_in_your_browser(client, home, opened):
    data = client.post("/api/jobs/1/prep")
    folder = home / "reports"
    assert data["files"] == [{"number": 1, "name": f"prep-Acme-{today()}.md"},
                             {"number": 2, "name": f"prep-Acme-{today()}.html"}]
    assert data["folder"] == str(folder)
    assert opened == [(folder / f"prep-Acme-{today()}.html").as_uri()]
    page = (folder / f"prep-Acme-{today()}.html").read_text(encoding="utf-8")
    assert "<h1>Interview prep: Backend Engineer at Acme</h1>" in page


def test_the_pack_is_summed_up_as_prep_does(client, opened):
    assert client.post("/api/jobs/1/prep")["lines"] == [
        "Your resume shows 3 of the 5 skills they ask for",
        "Stories to prepare: Python, PostgreSQL, Backend Development",
        "Gaps: Kubernetes (required), Rust (nice to have)",
        "Years: the job asks 5+, you have 6",
        "You know Priya Sharma (SDE 2) here",
    ]


def test_a_second_pack_on_a_day_takes_the_place_of_the_first(client, home, opened):
    first = client.post("/api/jobs/1/prep")["files"]
    assert client.post("/api/jobs/1/prep")["files"] == first
    assert len(list((home / "reports").iterdir())) == 2
    assert len(opened) == 2


def test_a_job_without_skills_says_so(client, home, opened):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "3", "Office Manager", "Initech", "https://jobs.lever.co/initech/3")],
                          datetime.now(timezone.utc))
    assert client.post("/api/jobs/2/prep")["lines"] == ["No skills found in the job.",
                                                        "Years: the job doesn't say, you have 6"]


def test_the_pack_needs_your_resume(client, home, opened):
    (home / "resume.txt").unlink()
    response = client.send("POST", "/api/jobs/1/prep", {})
    assert response.status == 400
    assert response.json["error"].startswith("Resume not found at ")
    assert (opened, (home / "reports").exists()) == ([], False)


def test_a_pack_is_written_only_from_the_app_for_a_job_that_is_there(client, home, opened):
    response = client.send("POST", "/api/jobs/99/prep", {})
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})
    assert client.send("GET", "/api/jobs/1/prep").status == 405
    assert client.send("POST", "/api/jobs/1/prep", {}, Origin="http://evil.example").status == 403
    assert (opened, (home / "reports").exists()) == ([], False)
