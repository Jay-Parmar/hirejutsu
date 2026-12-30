from datetime import datetime, timedelta, timezone

import pytest
from docx import Document

from hirejutsu import applications
from hirejutsu.cli import main
from hirejutsu.commands import report as report_command
from hirejutsu.commands.prep import submitted_resume
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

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
DATA = Job("lever", "2", "Data Engineer", "Acme Inc.", "https://jobs.lever.co/acme/2")


def days_ago(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


def day(days):
    """The date in your time zone of a time some days ago."""
    return days_ago(days).astimezone().date().isoformat()


def today():
    return datetime.now().astimezone().date().isoformat()


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\ncompanies:\n  builtin: false\n", encoding="utf-8")
    (tmp_path / "resume.yaml").write_text(BANK, encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text(
        "first_name: Asha\nlast_name: Rao\nlinks:\n  github: https://github.com/asha\n", encoding="utf-8")
    (tmp_path / "people.yaml").write_text("- {name: Priya Sharma, company: Acme, position: SDE 2}\n", encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME, DATA], days_ago(40))
        store.set_status(2, "applied", at=days_ago(30))
        store.set_status(2, "rejected", at=days_ago(20))
        store.set_status(1, "applied", at=days_ago(10))
        store.add_note(1, "Emailed jobs@acme.com", at=days_ago(9))
        store.set_status(1, "interview", "call on Tuesday", at=days_ago(1))
    return tmp_path


@pytest.fixture
def opened(monkeypatch):
    urls = []
    monkeypatch.setattr(report_command, "open_url", urls.append)
    return urls


def prep(home, *args):
    return main(["--home", str(home), "prep", *args])


def saved(home, suffix="md", company="Acme"):
    return (home / "reports" / f"prep-{company}-{today()}.{suffix}").read_text(encoding="utf-8")


def test_prep_writes_the_pack_for_a_saved_job(home, capsys):
    assert prep(home, "1") == 0
    out = capsys.readouterr().out
    folder = home / "reports"
    assert f"Saved {folder / f'prep-Acme-{today()}.md'}" in out
    assert f"Saved {folder / f'prep-Acme-{today()}.html'}" in out
    text = saved(home)
    assert text.startswith("# Interview prep: Backend Engineer at Acme\n")
    assert f"Bengaluru | https://boards.greenhouse.io/acme/jobs/1 | id 1 | applied on {day(10)}\n" in text
    assert f"- {day(1)} interview: call on Tuesday\n" in text
    assert "- Python (required)\n  - Built payment APIs in Python and Django. (Senior Engineer at Globex)\n" in text
    assert "- Kubernetes (required): expect a question on it." in text
    assert "- Practices: Backend Development, System Design\n- Years: the job asks 5+, you have 6\n" in text
    assert f"- Data Engineer (id 2): applied on {day(30)}, rejected on {day(20)}\n" in text
    assert "- Priya Sharma, SDE 2: not asked yet\n" in text
    assert f"- jobs@acme.com on {day(9)}\n" in text
    assert "Careers page: https://job-boards.greenhouse.io/acme\n" in text
    assert "- [ ] Check whether you sent resume.txt (unconfirmed)\n" in text
    assert "- [ ] Links to have ready: https://boards.greenhouse.io/acme/jobs/1, https://github.com/asha\n" in text
    assert "<h1>Interview prep: Backend Engineer at Acme</h1>" in saved(home, "html")


def test_prep_sums_up_the_pack(home, capsys):
    assert prep(home, "1") == 0
    assert capsys.readouterr().out.splitlines()[:6] == [
        "Interview prep for Backend Engineer at Acme (id 1)",
        "Your resume shows 3 of the 5 skills they ask for",
        "Stories to prepare: Python, PostgreSQL, Backend Development",
        "Gaps: Kubernetes (required), Rust (nice to have)",
        "Years: the job asks 5+, you have 6",
        "You know Priya Sharma (SDE 2) here",
    ]


def test_the_summary_says_when_the_job_names_no_skills(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "3", "Office Manager", "Initech", "https://jobs.lever.co/initech/3")],
                          days_ago(1))
    assert prep(home, "3") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:3] == ["Interview prep for Office Manager at Initech (id 3)", "No skills found in the job.",
                         "Years: the job doesn't say, you have 6"]
    assert lines[3].startswith("Saved ")


def test_without_a_bank_the_evidence_comes_from_your_resume(home):
    (home / "resume.yaml").unlink()
    assert prep(home, "1") == 0
    assert "- Python (required)\n  - From your resume: Built payment APIs in Python on AWS\n" in saved(home)


def test_prep_uses_the_main_resume_when_an_alternate_is_missing(home):
    (home / "config.yaml").write_text("resume: resume.txt\nresumes: [missing.pdf]\n")
    assert prep(home, "1") == 0
    assert "Built payment APIs in Python on AWS" in saved(home)


def test_the_checklist_names_the_resume_tailored_for_the_company(home):
    (home / "tailored").mkdir()
    (home / "tailored" / f"Asha_Rao_Resume_Acme_{day(11)}.docx").write_bytes(b"")
    assert prep(home, "1") == 0
    guess = f"Asha_Rao_Resume_Acme_{day(11)}.docx in the tailored folder"
    assert f"Check whether you sent {guess} (unconfirmed)\n" in saved(home)


def test_confirmed_resume_wins_over_another_role_at_the_same_company(home):
    (home / "resume.yaml").unlink()
    folder = home / "tailored"
    folder.mkdir()
    original = folder / f"Resume_Acme_{today()}.docx"
    other = folder / f"Resume_Acme_{today()}_2.docx"
    document = Document()
    document.add_paragraph("Deployed services on Kubernetes for Acme")
    document.save(original)
    other.write_bytes(b"other posting")
    plan = {"portal": "greenhouse", "job_key": ACME.key, "url": ACME.url,
            "resume": applications.attachment(original),
            "cover_letter": {"path": "private/cover.docx", "sha256": "a" * 64}}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "new")
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "ready_for_review"})
        store.release_application(1)
        store.set_status(1, "applied", confirm_plan=plan)
    assert prep(home, "1") == 0
    text = saved(home)
    assert f"at hand: {original.name}" in text
    assert "Review the submitted cover letter cover.docx" in text
    assert "Deployed services on Kubernetes for Acme" in text
    assert other.name not in text and "private" not in text

    original.write_bytes(b"changed after submission")
    assert prep(home, "1") == 0
    assert "The confirmed resume is missing or changed. Prep uses resume.txt for examples." in saved(home)
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "new")
    assert prep(home, "1") == 0
    assert "(unconfirmed)" in saved(home)
    assert "Review the submitted cover letter" not in saved(home)


def test_confirmed_resume_can_share_bytes_but_cannot_select_an_unlisted_path(tmp_path):
    folder = tmp_path / "tailored"
    folder.mkdir()
    original = tmp_path / "backend.txt"
    original.write_text("Python")
    file = {"name": original.name, "sha256": applications.attachment(original)["sha256"]}
    copy = tmp_path / "copy.txt"
    copy.write_bytes(original.read_bytes())
    original.write_text("Changed")
    resumes = {original: "Changed", copy: "Python"}
    assert submitted_resume(folder, resumes, file) == {copy: "Python"}
    assert submitted_resume(folder, {}, {**file, "name": "../copy.txt"}) == {}


def test_prep_takes_todays_pick_numbers(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(2), 0.5)])
    assert prep(home, "-t", "1") == 0
    assert saved(home, company="Acme_Inc").startswith("# Interview prep: Data Engineer at Acme Inc.\n")


def test_prep_of_an_unknown_job(home, capsys):
    assert prep(home, "99") == 2
    assert "No job with id 99" in capsys.readouterr().out


def test_open_shows_the_html_page(home, opened):
    assert prep(home, "1", "--open") == 0
    assert opened == [(home / "reports" / f"prep-Acme-{today()}.html").as_uri()]
