from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from fakes import FakePage

from hirejutsu import browser
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.workday import Field, job_page

DETAILS = "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\nphone: 9876543210\n"
SAVED = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Backend-Engineer_R1"
LINK = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R1"


def write_docx(path, text):
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(path)


def make_home(tmp_path):
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
    write_docx(tmp_path / "resume.docx", "Asha Rao\nBackend Engineer\nPython, Django")
    write_docx(tmp_path / "platform.docx", "Asha Rao\nPlatform Engineer\nPython, Kubernetes, Terraform")
    (tmp_path / "config.yaml").write_text("resume: resume.docx\nresumes: [platform.docx]\n", encoding="utf-8")
    job = Job("workday", "acme:R1", "Platform Engineer", "Acme", SAVED, description="Requirements:\n- Kubernetes, Terraform")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
    return str(tmp_path)


def experience(monkeypatch):
    """Opens a fake My Experience step with a resume box instead of a browser."""
    box = Field(1, ("file-upload-input-ref",), "Upload a file (5MB max)", "file", section="Resume/CV")
    page = FakePage([box], steps=["current step 2 of 3 My Experience", "current step 3 of 3 Review"])

    @contextmanager
    def open_window(settings, headless=False):
        yield page

    monkeypatch.setattr(browser, "open_window", open_window)
    return page


def test_a_job_page_is_the_same_whatever_the_language_query_or_apply_form():
    for link in (
        "acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R1",
        "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Backend-Engineer_R1/?source=LinkedIn",
        "https://ACME.wd5.myworkdayjobs.com/en-GB/External/job/Pune/Backend-Engineer_R1/apply/applyManually",
    ):
        assert job_page(link) == job_page(SAVED)
    assert job_page(SAVED.replace("R1", "R2")) != job_page(SAVED)


def test_the_version_that_fits_the_saved_job_best_is_uploaded(tmp_path, capsys, monkeypatch):
    page = experience(monkeypatch)
    assert main(["--home", make_home(tmp_path), "workday", LINK]) == 0
    assert Path(page.value(1)).name == "platform.docx"
    assert "Uploading platform.docx, the resume that fits Platform Engineer at Acme best." in capsys.readouterr().out


def test_a_link_no_saved_job_has_gets_your_resume(tmp_path, capsys, monkeypatch):
    page = experience(monkeypatch)
    assert main(["--home", make_home(tmp_path), "workday", LINK.replace("R1", "R2")]) == 0
    assert Path(page.value(1)).name == "resume.docx"
    assert "No saved job has this link, so hirejutsu uploads resume.docx." in capsys.readouterr().out


def test_resume_chooses_the_resume_to_upload(tmp_path, monkeypatch):
    page = experience(monkeypatch)
    home = make_home(tmp_path)
    write_docx(tmp_path / "other.docx", "Asha Rao")
    assert main(["--home", home, "workday", LINK, "--resume", "other.docx"]) == 0
    assert Path(page.value(1)).name == "other.docx"


def test_a_chosen_resume_that_is_not_there_stops_before_the_window_opens(tmp_path, capsys, monkeypatch):
    page = experience(monkeypatch)
    assert main(["--home", make_home(tmp_path), "workday", LINK, "--resume", "gone.pdf"]) == 2
    assert "Resume not found at" in capsys.readouterr().out
    assert page.url == ""
