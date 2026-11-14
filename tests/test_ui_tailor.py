"""Tailor from the Job screen: a resume and cover note for one job from your bullet bank, as tailor writes them."""

import queue
from datetime import datetime, timezone

import pytest
from fakes import fixture

from hirejutsu.bank import load_bank
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import files, tailor
from uiclient import AppClient

BANK = """
summaries:
  - Backend engineer who builds payment APIs in Python.
skills:
  Languages: [Go, Python]
work:
  - title: Senior Engineer
    company: Globex
    start: 2021-04
    end:
    bullets:
      - Built payment APIs in Python and Django.
      - Ran the book club.
"""
ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1",
           description="Python, Django and Kafka.")


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Backend Engineer, Globex, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n",
                                             encoding="utf-8")
    (tmp_path / "resume.yaml").write_text(BANK, encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME], datetime.now(timezone.utc))
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def today() -> str:
    return datetime.now().astimezone().date().isoformat()


def test_tailor_writes_a_resume_and_cover_note_for_the_job(client, home):
    data = client.post("/api/jobs/1/tailor")
    names = [f"Asha_Rao_Resume_Acme_{today()}.docx", f"Asha_Rao_Resume_Acme_{today()}.md",
             f"Asha_Rao_Cover_Note_Acme_{today()}.txt", f"Asha_Rao_Cover_Note_Acme_{today()}.docx"]
    assert data["files"] == [{"number": number, "name": name} for number, name in enumerate(names, start=1)]
    assert data["folder"] == str(home / "tailored")
    assert sorted(path.name for path in (home / "tailored").iterdir()) == sorted(names)
    note = (home / "tailored" / names[2]).read_text(encoding="utf-8")
    assert "I would like to apply for the Backend Engineer role at Acme. I have 6 years of experience." in note


def test_tailor_says_what_it_chose_as_tailor_does(client):
    assert client.post("/api/jobs/1/tailor")["lines"] == [
        "Skills matched: Backend Development, Python, Django (3 of the job's 4)",
        "Not on the resume: Apache Kafka",
        "Senior Engineer at Globex: 2 of 2 bullets",
        "About 14 of 52 lines",
    ]


def test_the_files_tailor_wrote_can_be_opened(client, home, monkeypatch):
    opened = []
    monkeypatch.setattr(files, "open_file", opened.append)
    data = client.post("/api/jobs/1/tailor")
    client.post(f"/api/files/{data['files'][0]['number']}/open")
    client.post(f"/api/files/{data['files'][0]['number']}/folder")
    assert opened == [home / "tailored" / data["files"][0]["name"], home / "tailored"]


def test_a_second_resume_on_a_day_is_numbered_and_none_is_written_over(client, home):
    first = client.post("/api/jobs/1/tailor")["files"]
    second = client.post("/api/jobs/1/tailor")["files"]
    assert second[0] == {"number": 5, "name": f"Asha_Rao_Resume_Acme_{today()}_2.docx"}
    assert len(list((home / "tailored").iterdir())) == 8
    assert first[0]["number"] == 1


def test_tailor_says_when_the_resume_runs_over_a_page(client, home):
    (home / "config.yaml").write_text("resume: resume.txt\ntailor:\n  max_lines: 10\n", encoding="utf-8")
    lines = client.post("/api/jobs/1/tailor")["lines"]
    assert lines[2:] == ["Senior Engineer at Globex: 1 of 2 bullets",
                         "About 13 lines, more than the 10 of one page. Shorten some bullets in resume.yaml."]


def test_tailor_says_when_your_name_is_missing(client, home):
    (home / "applicant.yaml").write_text("email: asha@example.com\n", encoding="utf-8")
    data = client.post("/api/jobs/1/tailor")
    assert data["lines"][0] == "Your name is missing from your details, so the resume has none."
    assert data["files"][0]["name"] == f"Resume_Acme_{today()}.docx"


def test_without_a_bank_tailor_names_the_file_to_start(client, home):
    (home / "resume.yaml").unlink()
    assert client.post("/api/jobs/1/tailor") == {"missing": str(home / "resume.yaml")}
    assert not (home / "tailored").exists()


def test_a_bank_without_bullets_says_where_to_add_them(client, home):
    (home / "resume.yaml").write_text("skills:\n  Languages: [Go]\n", encoding="utf-8")
    response = client.send("POST", "/api/jobs/1/tailor", {})
    assert (response.status, response.json) == (
        400, {"error": f"No bullets in {home / 'resume.yaml'} yet. Add yours under work."})


def test_a_bank_with_a_mistake_says_what_it_is(client, home):
    (home / "resume.yaml").write_text("jobs: []\n", encoding="utf-8")
    response = client.send("POST", "/api/jobs/1/tailor", {})
    assert response.status == 400
    assert response.json["error"].startswith("Unknown section 'jobs' in ")


def test_tailoring_an_unknown_job_writes_nothing(client, home):
    response = client.send("POST", "/api/jobs/99/tailor", {})
    assert (response.status, response.json) == (404, {"error": "No job with id 99"})
    assert client.send("GET", "/api/jobs/1/tailor").status == 405
    assert client.send("POST", "/api/jobs/1/tailor", {}, X_Hirejutsu_Token=None).status == 403
    assert not (home / "tailored").exists()


def test_the_bank_starts_from_your_resume_as_tailor_init_does(client, home):
    (home / "resume.yaml").unlink()
    (home / "resume.txt").write_text(fixture("resume_sample.txt") + "AWARDS\nHackathon winner\n", encoding="utf-8")
    assert client.post("/api/bank/start") == {"name": "resume.yaml", "lines": [
        f"Created {home / 'resume.yaml'} from your resume: 4 jobs, 6 bullets, 0 projects and 1 school.",
        "It ends with 1 line from your resume that fit no section, as comments.",
        "Where each line went is a guess, so check the file before you tailor a resume.",
    ]}
    assert load_bank(home / "resume.yaml").work[1].company == "Globex Corp"
    assert client.post("/api/jobs/1/tailor")["files"][0]["name"] == f"Asha_Rao_Resume_Acme_{today()}.docx"


def test_starting_the_bank_never_writes_over_it(client, home):
    response = client.send("POST", "/api/bank/start", {})
    assert (response.status, response.json) == (
        400, {"error": f"{home / 'resume.yaml'} is there already, so it was left as it is."})
    assert (home / "resume.yaml").read_text(encoding="utf-8") == BANK


def test_the_bank_needs_a_resume_to_start_from(client, home):
    (home / "resume.yaml").unlink()
    (home / "resume.txt").unlink()
    response = client.send("POST", "/api/bank/start", {})
    assert response.status == 400
    assert response.json["error"].startswith("Resume not found at ")
    assert not (home / "resume.yaml").exists()


def test_open_the_bank_in_your_editor(client, home, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(tailor, "edit_file", opened.put)
    assert client.post("/api/bank/open") == {}
    assert opened.get(timeout=10) == home / "resume.yaml"


def test_a_bank_that_is_not_there_is_not_opened(client, home, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(tailor, "edit_file", opened.put)
    (home / "resume.yaml").unlink()
    response = client.send("POST", "/api/bank/open", {})
    assert (response.status, response.json) == (
        400, {"error": f"No bullets at {home / 'resume.yaml'} yet. Start them from your resume first."})
    assert client.send("GET", "/api/bank/open").status == 405
    assert opened.empty()
