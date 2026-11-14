"""What the Your resume part of Insights gets: what hirejutsu read from your resume, its versions and your bank."""

import pytest

from uiclient import AppClient

RESUME = "Senior Data Analyst, Acme, 2015 - 2020\nSQL, Python, Tableau, Excel and Power BI\n"
BANK = """
work:
  - title: Senior Engineer
    company: Globex
    bullets:
      - Built payment APIs in Python and Django.
      - Ran the book club.
projects:
  - name: Streamer
    bullets:
      - Wrote a Kafka consumer in Go.
education:
  - school: University of Mumbai
"""


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def test_resume_gives_what_was_read_from_your_resume(client, home):
    assert client.get("/api/resume")["read"] == {
        "problem": "",
        "file": "resume.txt",
        "path": str(home / "resume.txt"),
        "characters": len(RESUME),
        "skills": ["SQL", "Python", "Tableau", "Excel", "Power BI", "Business Intelligence"],
        "titles": ["Senior Data Analyst"],
        "years": "5",
        "places": ["remote"],
        "few": False,
    }


def test_what_you_set_in_the_config_comes_first(client, home):
    (home / "config.yaml").write_text(
        "resume: resume.txt\nprofile:\n  skills: [Go]\n  titles: [Backend Engineer]\n  years: 7.5\n"
        "  locations: [Pune]\n", encoding="utf-8")
    read = client.get("/api/resume")["read"]
    assert read["skills"][:2] == ["Go", "SQL"]
    assert (read["titles"], read["years"], read["places"]) == (["Backend Engineer"], "7.5", ["Pune"])


def test_few_skills_are_marked_as_few(client, home):
    (home / "resume.txt").write_text("Python developer", encoding="utf-8")
    read = client.get("/api/resume")["read"]
    assert (read["skills"], read["years"], read["few"]) == (["Python"], "unknown", True)


def test_a_resume_that_cannot_be_read_says_why(client, home):
    (home / "resume.txt").unlink()
    data = client.get("/api/resume")
    assert data["read"] == {"problem": f"Resume not found at {home / 'resume.txt'}. Set 'resume' in the config."}
    assert data["versions"] == {"problem": "", "files": []}
    assert data["bank"]["there"] is False


def test_resume_gives_the_skills_each_other_version_shows(client, home):
    (home / "backend.md").write_text("Go and Kubernetes", encoding="utf-8")
    (home / "config.yaml").write_text("resume: resume.txt\nresumes: [backend.md, data.pdf]\n", encoding="utf-8")
    assert client.get("/api/resume")["versions"] == {"problem": "", "files": [
        {"name": "backend.md", "skills": ["Go", "Kubernetes"], "problem": ""},
        {"name": "data.pdf", "skills": [],
         "problem": f"Resume version not found at {home / 'data.pdf'}. Fix 'resumes' in the config."},
    ]}


def test_versions_that_are_not_a_list_say_so(client, home):
    (home / "config.yaml").write_text("resume: resume.txt\nresumes: backend.md\n", encoding="utf-8")
    assert client.get("/api/resume")["versions"] == {
        "problem": "'resumes' in the config must be a list of files, like [backend.pdf, data.pdf]", "files": [],
    }


def test_resume_says_when_there_is_no_bullet_bank(client, home):
    assert client.get("/api/resume")["bank"] == {
        "name": "resume.yaml", "path": str(home / "resume.yaml"), "there": False, "line": "", "problem": "",
    }


def test_resume_counts_what_is_in_your_bullet_bank(client, home):
    (home / "resume.yaml").write_text(BANK, encoding="utf-8")
    bank = client.get("/api/resume")["bank"]
    assert (bank["there"], bank["problem"]) == (True, "")
    assert bank["line"] == "1 job, 3 bullets, 1 project and 1 school in resume.yaml."


def test_a_bank_without_bullets_says_where_to_add_them(client, home):
    (home / "resume.yaml").write_text("work: []\n", encoding="utf-8")
    assert client.get("/api/resume")["bank"]["line"] == "No bullets in resume.yaml yet. Add yours under work."


def test_a_bank_with_a_mistake_says_what_it_is(client, home):
    (home / "resume.yaml").write_text("jobs: []\n", encoding="utf-8")
    bank = client.get("/api/resume")["bank"]
    assert (bank["there"], bank["line"]) == (True, "")
    assert bank["problem"].startswith("Unknown section 'jobs' in ")
