"""What the setup gets and sends: whether a new user needs it, and the resume chosen in it."""

import base64
import shutil
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter

from hirejutsu.config import template
from hirejutsu.ui.api import setup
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


def encoded(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def test_the_resume_chosen_is_kept_in_the_data_folder_and_used(tmp_path, client):
    assert client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME)}) == READ
    assert (tmp_path / "cv.txt").read_bytes() == RESUME.encode()
    config = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    assert config == template().replace("resume: resume.pdf", "resume: cv.txt")
    assert client.get("/api/setup")["needed"] is False
    assert client.get("/api/setup")["step"] == "search"
    assert client.send("POST", "/api/setup/progress", {"step": "unknown"}).status == 400
    assert client.post("/api/setup/progress", {"step": "details"}) == {"step": "details"}
    assert client.get("/api/setup")["step"] == "details"
    assert client.post("/api/setup/progress", {"step": "done"}) == {}
    assert "step" not in client.get("/api/setup")


def test_updating_a_working_resume_does_not_restart_setup(tmp_path, client):
    (tmp_path / "config.yaml").write_text("resume: previous.txt\n", encoding="utf-8")
    (tmp_path / "previous.txt").write_text(RESUME, encoding="utf-8")
    client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME)})
    assert "step" not in client.get("/api/setup")


def test_choosing_a_resume_changes_only_its_line_in_the_config(tmp_path, client):
    config = "# Mine\nresume: old.pdf  # the one I send\nprofile:\n  years: 5\n"
    (tmp_path / "config.yaml").write_text(config, encoding="utf-8")
    client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME)})
    assert (tmp_path / "config.yaml").read_text(encoding="utf-8") == config.replace("old.pdf", "cv.txt")


@pytest.mark.parametrize("sent, kept", [
    ("Asha Rao CV.txt", "Asha Rao CV.txt"),
    ("C:\\Users\\asha\\Desktop\\cv.txt", "cv.txt"),
    ("../../config.md", "config.md"),
    ("My Resume (final).TXT", "My Resume final.txt"),
    ("..txt", "resume.txt"),
    ("  -rf .txt", "rf.txt"),
    ("cv\x00\n.md", "cv.md"),
    ("con.txt", "resume con.txt"),
    ("con .old.md", "resume con .old.md"),
    ("LPT1.old.md", "resume LPT1.old.md"),
    ("R\u00e9sum\u00e9.md", "R\u00e9sum\u00e9.md"),
    ("a" * 100 + ".txt", "a" * 80 + ".txt"),
])
def test_a_resume_is_kept_under_a_clean_version_of_its_own_name(tmp_path, client, sent, kept):
    assert client.post("/api/setup/resume", {"name": sent, "data": encoded(RESUME)})["name"] == kept
    assert (tmp_path / kept).read_bytes() == RESUME.encode()


def test_only_the_kinds_of_resume_hirejutsu_reads_are_taken(tmp_path, client):
    for name in ("cv.exe", "cv.txt.exe", "cv", "cv.doc", ".bashrc", ""):
        response = client.send("POST", "/api/setup/resume", {"name": name, "data": encoded(RESUME)})
        assert (response.status, response.json) == (400, {"error": "Choose a .pdf, .docx, .txt or .md file"})
    assert [path.name for path in tmp_path.iterdir()] == ["hirejutsu.db"]


def test_an_empty_or_broken_file_is_refused(tmp_path, client):
    for data, error in (("", "That file is empty"), ("not base64!", "The file did not arrive whole. Choose it again.")):
        response = client.send("POST", "/api/setup/resume", {"name": "cv.txt", "data": data})
        assert (response.status, response.json) == (400, {"error": error})
    assert not (tmp_path / "cv.txt").exists()


def test_a_different_file_of_the_same_name_is_only_replaced_when_you_say_so(tmp_path, client):
    (tmp_path / "cv.txt").write_bytes(b"Old resume\n")
    assert client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME)}) == {"exists": "cv.txt"}
    assert (tmp_path / "cv.txt").read_bytes() == b"Old resume\n"
    assert not (tmp_path / "config.yaml").exists()
    assert client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME), "replace": True}) == READ
    assert (tmp_path / "cv.txt").read_bytes() == RESUME.encode()


def test_the_same_file_again_needs_no_asking(tmp_path, client):
    (tmp_path / "cv.txt").write_bytes(RESUME.encode())
    assert client.post("/api/setup/resume", {"name": "cv.txt", "data": encoded(RESUME)}) == READ


def test_a_resume_that_can_not_be_read_is_refused_and_not_kept(tmp_path, client):
    blank = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(blank)
    scanned = ("No text found in scan.pdf, it looks like a scanned PDF. Export your resume as a text PDF, or use a "
               ".docx or .txt file.")
    for name, data, error in (("scan.pdf", blank.getvalue(), scanned),
                              ("cv.docx", b"not a document", "Cannot read cv.docx: it is not a valid .docx file."),
                              ("cv.txt", b" \n", "No text found in cv.txt")):
        response = client.send("POST", "/api/setup/resume", {"name": name, "data": base64.b64encode(data).decode()})
        assert (response.status, response.json) == (400, {"error": error})
    response = client.send("POST", "/api/setup/resume", {"name": "cv.pdf", "data": encoded("not a pdf")})
    assert response.status == 400 and response.json["error"].startswith("Cannot read cv.pdf: ")
    assert [path.name for path in tmp_path.iterdir()] == ["hirejutsu.db"]


def test_a_file_that_trips_the_reader_is_refused_too(tmp_path, client, monkeypatch):
    def broken(path):
        raise ValueError("odd object")

    monkeypatch.setattr(setup, "read_text", broken)
    response = client.send("POST", "/api/setup/resume", {"name": "cv.pdf", "data": encoded("%PDF-1.7")})
    assert (response.status, response.json) == (
        400, {"error": "Can't read cv.pdf. Save it again from your editor, or use a .docx or .txt file."}
    )
    assert not (tmp_path / "cv.pdf").exists()


def test_a_resume_of_up_to_5_mb_may_be_sent(client):
    response = client.send("POST", "/api/setup/resume", {"name": "cv.exe", "data": "A" * 6_000_000})
    assert (response.status, response.json) == (400, {"error": "Choose a .pdf, .docx, .txt or .md file"})
    big = base64.b64encode(b"x" * 5_000_001).decode()
    response = client.send("POST", "/api/setup/resume", {"name": "cv.txt", "data": big})
    assert (response.status, response.json) == (400, {"error": "That file is over 5 MB. Choose a smaller one."})
    response = client.send("POST", "/api/setup/resume", None, Content_Length="7000001")
    assert (response.status, response.json) == (413, {"error": "Too much data"})
    response = client.send("POST", "/api/open", None, Content_Length="1000001")
    assert (response.status, response.json) == (413, {"error": "Too much data"})
