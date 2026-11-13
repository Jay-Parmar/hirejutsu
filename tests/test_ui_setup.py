"""What the setup gets and sends: whether a new user needs it, and the resume chosen in it."""

import shutil
from pathlib import Path

import pytest

from uiclient import AppClient

FIXTURES = Path(__file__).parent / "fixtures"
RESUME = """Asha Rao
asha@example.com | +91 98765 43210 | linkedin.com/in/asha-rao
Backend Engineer

Experience
Backend Engineer, Acme, 2019 - 2024
- Built Django services in Python on AWS
- Ran PostgreSQL and Redis
"""
READ = {"name": "cv.txt", "read": True, "skills": ["Backend Development", "Django", "Python", "AWS", "PostgreSQL",
                                                   "Redis"], "titles": ["Backend Engineer"], "years": 5}


@pytest.fixture
def client(tmp_path):
    with AppClient(tmp_path) as client:
        yield client


def test_a_data_folder_without_a_config_needs_the_setup(tmp_path, client):
    assert client.get("/api/setup") == {
        "needed": True, "folder": str(tmp_path), "resume": {"name": "resume.pdf", "read": False, "problem": ""},
    }


def test_a_resume_that_reads_still_needs_a_config(tmp_path, client):
    shutil.copy(FIXTURES / "resume.pdf", tmp_path / "resume.pdf")
    data = client.get("/api/setup")
    assert (data["needed"], data["resume"]["read"]) == (True, True)
    assert data["resume"]["titles"] == ["Senior Software Engineer"]


def test_a_config_whose_resume_is_not_there_needs_the_setup(tmp_path, client):
    (tmp_path / "config.yaml").write_text("resume: cv.txt\n", encoding="utf-8")
    data = client.get("/api/setup")
    assert (data["needed"], data["resume"]) == (True, {"name": "cv.txt", "read": False, "problem": ""})


def test_a_config_with_a_resume_that_reads_needs_no_setup(tmp_path, client):
    (tmp_path / "config.yaml").write_text("resume: cv.txt\n", encoding="utf-8")
    (tmp_path / "cv.txt").write_text(RESUME, encoding="utf-8")
    data = client.get("/api/setup")
    assert (data["needed"], data["resume"]) == (False, READ)


def test_a_resume_that_can_not_be_read_needs_the_setup_and_says_why(tmp_path, client):
    (tmp_path / "config.yaml").write_text("resume: cv.docx\n", encoding="utf-8")
    (tmp_path / "cv.docx").write_bytes(b"not a document")
    data = client.get("/api/setup")
    assert data["needed"] is True
    assert data["resume"] == {"name": "cv.docx", "read": False,
                              "problem": f"Cannot read {tmp_path / 'cv.docx'}: it is not a valid .docx file."}
