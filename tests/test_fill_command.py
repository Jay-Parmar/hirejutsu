import json
import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from docx import Document
from fakes import FakePage

from hirejutsu import browser, greenhouse_application, lever_application, tailor
from hirejutsu.applicant import load_applicant
from hirejutsu.bank import Bank
from hirejutsu.cli import main
from hirejutsu.config import load_config
from hirejutsu.forms import Field, WindowClosed
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

DETAILS = "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\nphone: 9876543210\n"
EMBEDDED = "https://acme.example/jobs/777?gh_jid=777"


class FakeForm(FakePage):
    """Stands in for the tab of a one-page form, which shows after some looks. The window closes after some waits."""

    def __init__(self, fields=(), shows_after=0, open_for=8):
        super().__init__(fields)
        self.looks = 0
        self.shows_after = shows_after
        self.open_for = open_for

    def fields(self):
        self.looks += 1
        return super().fields() if self.looks > self.shows_after else []

    def wait(self, seconds: float) -> None:
        self.open_for -= 1
        if self.open_for < 0:
            raise WindowClosed
        self.waited += seconds


def embedded(**window):
    """An embedded form with a name, an email and a question."""
    fields = [
        Field(1, ("name",), "Full name", required=True),
        Field(2, ("email",), "Email", required=True),
        Field(3, ("cards[a][field0]",), "Why Acme?", "textarea", required=True),
    ]
    return FakeForm(fields, **window)


def make_home(tmp_path):
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
    return str(tmp_path)


def fake_window(monkeypatch, page):
    """Opens page instead of a browser, and returns how each window was opened."""
    opened = []

    @contextmanager
    def open_window(settings, headless=False, form=False):
        opened.append((settings, form))
        yield page

    monkeypatch.setattr(browser, "open_window", open_window)
    return opened


def test_a_link_is_opened_on_its_form_and_the_form_filled(tmp_path, capsys, monkeypatch):
    page = embedded()
    opened = fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", "acme.example/jobs/777?gh_jid=777"]) == 0
    out = capsys.readouterr().out
    assert page.url == EMBEDDED
    assert (opened[0][0]["profile_folder"], opened[0][1]) == (tmp_path.resolve() / "browser", True)
    assert f"Opening {EMBEDDED} in Microsoft Edge." in out
    assert "Greenhouse form: filled 2 fields" in out
    assert "Full name: Asha Rao" in out
    assert "Left for you: Why Acme? (required)" in out
    assert "Check the form, fill in the rest and submit it yourself." in out
    assert "hirejutsu stops when you close the window." in out


def test_the_form_is_filled_once_it_shows(tmp_path, capsys, monkeypatch):
    page = embedded(shows_after=3)
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", EMBEDDED]) == 0
    assert page.value(1) == "Asha Rao"
    assert "hirejutsu fills the Greenhouse form when it shows." in capsys.readouterr().out


def test_closing_the_window_before_the_form_shows(tmp_path, capsys, monkeypatch):
    page = embedded(shows_after=10, open_for=3)
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", EMBEDDED]) == 0
    assert page.value(1) == ""
    assert "The window was closed before the form was filled." in capsys.readouterr().out


def test_a_link_that_is_no_form_hirejutsu_fills_is_refused(tmp_path, capsys, monkeypatch):
    opened = fake_window(monkeypatch, embedded())
    assert main(["--home", make_home(tmp_path), "fill", "www.linkedin.com/jobs/view/123"]) == 2
    out = capsys.readouterr().out
    assert "https://www.linkedin.com/jobs/view/123 is not a job on Greenhouse, Lever, Ashby or Workday." in out
    assert "use 'hirejutsu workday <link>'" in out
    assert opened == []


def write_docx(path, text):
    document = Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    document.save(path)


def with_resumes(tmp_path):
    """A home with a resume, another version of it and a saved embedded Greenhouse job that the other version fits better."""
    home = make_home(tmp_path)
    write_docx(tmp_path / "resume.docx", "Asha Rao\nBackend Engineer\nPython, Django")
    write_docx(tmp_path / "platform.docx", "Asha Rao\nPlatform Engineer\nPython, Kubernetes, Terraform")
    (tmp_path / "config.yaml").write_text("resume: resume.docx\nresumes: [platform.docx]\n", encoding="utf-8")
    job = Job("remoteok", "777", "Platform Engineer", "Acme", EMBEDDED, description="Kubernetes, Terraform")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
    return home


def with_upload(**window):
    """An embedded form with a box for the resume."""
    fields = [Field(1, ("resume-upload-input", "resume"), "Resume/CV", "file"), Field(2, ("name",), "Full name")]
    return FakeForm(fields, **window)


def test_the_version_that_fits_the_saved_job_best_is_uploaded(tmp_path, capsys, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    assert main(["--home", with_resumes(tmp_path), "fill", f"{EMBEDDED}&source=LinkedIn"]) == 0
    assert Path(page.value(1)).name == "platform.docx"
    out = capsys.readouterr().out
    assert "Resume: platform.docx, the version that fits Platform Engineer at Acme best" in out
    assert "Resume/CV: platform.docx" in out


def test_a_link_no_saved_job_has_gets_your_resume(tmp_path, capsys, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    assert main(["--home", with_resumes(tmp_path), "fill", "https://acme.example/jobs/778?gh_jid=778"]) == 0
    assert Path(page.value(1)).name == "resume.docx"
    assert "Resume: resume.docx\n" in capsys.readouterr().out


NOTE = "Dear Hiring Manager,\n\nI would like to apply for the Platform Engineer role at Acme.\n"


def with_tailored(tmp_path):
    """A home where hirejutsu tailor wrote a resume and a cover note for the saved job."""
    home = with_resumes(tmp_path)
    write_tailored(tmp_path, 1)
    return home


def write_tailored(home, job_id):
    config = load_config(home)
    with Store(config.db_path) as store:
        target = store.get_job(job_id)
    resume = tailor.resume_for(target, Bank(), load_applicant(config), 52)
    return tailor.save(resume, NOTE, config, date(2026, 11, 12))


def test_what_tailor_wrote_for_the_posting_is_uploaded(tmp_path, capsys, monkeypatch):
    page = FakeForm([Field(1, ("resume",), "Resume/CV", "file"), Field(2, ("cover_letter",), "Cover Letter", "file")])
    fake_window(monkeypatch, page)
    assert main(["--home", with_tailored(tmp_path), "fill", EMBEDDED]) == 0
    assert Path(page.value(1)).name == "Asha_Rao_Resume_Acme_2026-11-12.docx"
    assert Path(page.value(2)).name == "Asha_Rao_Cover_Note_Acme_2026-11-12.docx"
    out = capsys.readouterr().out
    assert "Resume: Asha_Rao_Resume_Acme_2026-11-12.docx, tailored for Acme" in out
    assert "Cover letter: Asha_Rao_Cover_Note_Acme_2026-11-12.docx, tailored for Acme" in out
    assert "platform.docx" not in out


def test_a_link_with_the_same_posting_id_on_a_different_tenant_gets_no_tailored_files(tmp_path, monkeypatch):
    page = FakeForm([Field(1, ("resume",), "Resume/CV", "file"), Field(2, ("cover_letter",), "Cover Letter", "file")])
    fake_window(monkeypatch, page)
    home = with_tailored(tmp_path)
    assert main(["--home", home, "fill", EMBEDDED.replace("acme.", "other.")]) == 0
    assert Path(page.value(1)).name == "resume.docx"
    assert page.value(2) == ""


def test_the_cover_note_is_pasted_where_the_form_takes_it_as_text(tmp_path, monkeypatch):
    page = FakeForm([Field(1, ("comments",), "Add a cover letter or anything else you want to share.", "textarea")])
    fake_window(monkeypatch, page)
    assert main(["--home", with_tailored(tmp_path), "fill", EMBEDDED]) == 0
    assert page.value(1) == NOTE.strip()


def test_an_old_contact_stops_filling_unless_a_resume_is_chosen(tmp_path, monkeypatch, capsys):
    home = with_tailored(tmp_path)
    (tmp_path / "applicant.yaml").write_text(DETAILS.replace("Asha", "Dana"), encoding="utf-8")
    page = FakeForm([Field(1, ("resume",), "Resume", "file"), Field(2, ("cover_letter",), "Cover Letter", "file")])
    opened = fake_window(monkeypatch, page)
    assert main(["--home", home, "fill", "1"]) == 2
    assert "Tailor the documents" in capsys.readouterr().out
    assert opened == []
    write_docx(tmp_path / "new.docx", "Dana Rao")
    assert main(["--home", home, "fill", "1", "--resume", "new.docx"]) == 0
    assert Path(page.value(1)).name == "new.docx"
    assert not page.value(2)


def test_text_box_uses_selected_letter_even_when_a_sibling_text_file_exists(tmp_path, monkeypatch):
    page = FakeForm([Field(1, ("comments",), "Cover letter", "textarea")])
    fake_window(monkeypatch, page)
    home = make_home(tmp_path)
    write_docx(tmp_path / "note.docx", "My chosen letter")
    (tmp_path / "note.txt").write_text("An unrelated draft", encoding="utf-8")
    assert main(["--home", home, "fill", EMBEDDED, "--cover-letter", "note.docx"]) == 0
    assert page.value(1) == "My chosen letter"


def test_resume_and_cover_letter_choose_the_files_by_hand(tmp_path, capsys, monkeypatch):
    page = FakeForm([Field(1, ("resume",), "Resume/CV", "file"), Field(2, ("cover_letter",), "Cover Letter", "file")])
    fake_window(monkeypatch, page)
    home = with_tailored(tmp_path)
    write_docx(tmp_path / "other.docx", "Asha Rao")
    write_docx(tmp_path / "letter.docx", "Dear Acme")
    letter = str(tmp_path / "letter.docx")
    assert main(["--home", home, "fill", EMBEDDED, "--resume", "other.docx", "--cover-letter", letter]) == 0
    assert (Path(page.value(1)).name, Path(page.value(2)).name) == ("other.docx", "letter.docx")
    out = capsys.readouterr().out
    assert "Resume: other.docx\n" in out
    assert "Cover letter: letter.docx\n" in out


def test_a_cover_letter_you_chose_as_text_is_pasted(tmp_path, monkeypatch):
    page = FakeForm([Field(1, ("b2c3",), "Cover letter", "textarea")])
    fake_window(monkeypatch, page)
    home = make_home(tmp_path)
    (tmp_path / "letter.txt").write_text("Dear Acme,\n\nI would like to apply.\n", encoding="utf-8")
    assert main(["--home", home, "fill", EMBEDDED, "--cover-letter", "letter.txt"]) == 0
    assert page.value(1) == "Dear Acme,\n\nI would like to apply."


def test_a_chosen_file_that_is_not_there_stops_before_the_window_opens(tmp_path, capsys, monkeypatch):
    page = embedded()
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", EMBEDDED, "--cover-letter", "gone.pdf"]) == 2
    assert "Cover letter not found at" in capsys.readouterr().out
    assert page.url == ""


def test_a_resume_forms_cannot_read_is_left_for_you(tmp_path, capsys, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    home = make_home(tmp_path)
    (tmp_path / "resume.txt").write_text("Asha Rao\nBackend Engineer\nPython\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    assert main(["--home", home, "fill", EMBEDDED]) == 0
    assert page.value(1) == ""
    assert "Forms take a PDF or DOCX resume, so resume.txt is left for you to upload." in capsys.readouterr().out


def test_without_a_resume_the_rest_is_still_filled(tmp_path, capsys, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", EMBEDDED]) == 0
    assert (page.value(1), page.value(2)) == ("", "Asha Rao")
    assert "The resume upload is left for you." in capsys.readouterr().out


def test_a_saved_job_is_filled_by_its_id(tmp_path, capsys, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    assert main(["--home", with_resumes(tmp_path), "fill", "1"]) == 0
    assert page.url == EMBEDDED
    assert Path(page.value(1)).name == "platform.docx"
    assert "the version that fits Platform Engineer at Acme best" in capsys.readouterr().out


def test_a_pick_of_today_is_filled_by_its_number(tmp_path, monkeypatch):
    page = with_upload()
    fake_window(monkeypatch, page)
    home = with_resumes(tmp_path)
    other = Job("linkedin", "55", "Data Engineer", "Globex", "https://www.linkedin.com/jobs/view/55")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([other], datetime.now(timezone.utc))
        picks = [Match(store.get_job(2), 0.6), Match(store.get_job(1), 0.5)]
        store.record_picks(datetime.now().astimezone().date(), picks)
    assert main(["--home", home, "fill", "-t", "2"]) == 0
    assert page.url == EMBEDDED


@pytest.mark.parametrize("link", [
    "https://www.acme.com/careers/4012345",
    "https://www.acme.com/careers?gh_jid=4012345",
])
def test_a_saved_greenhouse_job_uses_the_verified_company_board(tmp_path, monkeypatch, link):
    home = make_home(tmp_path)
    (tmp_path / "companies.yaml").write_text("greenhouse:\n  acme: Acme\n", encoding="utf-8")
    (tmp_path / "resume.pdf").write_bytes((Path(__file__).parent / "fixtures" / "resume.pdf").read_bytes())
    job = Job("greenhouse", "4012345", "Backend Engineer", "Acme", link)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
    calls = []

    def checked(settings, url, details, resume, letter, handoff):
        calls.append((url, details.name, resume.name))
        handoff({"status": "ready_for_review", "reason": "form_filled"})

    monkeypatch.setattr(greenhouse_application, "run", checked)
    opened = fake_window(monkeypatch, embedded())
    assert main(["--home", home, "fill", "1"]) == 0
    assert main(["--home", home, "fill", link]) == 0
    tracked = link + ("&source=feed" if "?" in link else "?gh_jid=4012345&source=feed")
    assert main(["--home", home, "fill", tracked]) == 0
    with Store(tmp_path / "hirejutsu.db") as store:
        store.set_status(1, "applied")
    assert main(["--home", home, "fill", link, "--resume", "resume.pdf"]) == 2
    assert calls == [("https://job-boards.greenhouse.io/acme/jobs/4012345", "Asha Rao", "resume.pdf")] * 3
    assert not opened


@pytest.mark.parametrize("applied", [False, True])
def test_pasted_url_still_matches_earlier_plans_and_receipts(tmp_path, monkeypatch, capsys, applied):
    home = make_home(tmp_path)
    original = "https://jobs.lever.co/acme/engineer"
    job = Job("linkedin", "engineer", "Engineer", "Acme", original)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
        if applied:
            store.set_status(1, "applied")
        else:
            store.prepare_application(1, {"url": original + "/apply"})
        job.url = original.replace("acme", "acme-new")
        store.upsert_jobs([job], datetime.now(timezone.utc))
    opened = fake_window(monkeypatch, embedded())
    write_docx(tmp_path / "resume.docx", "Asha Rao")
    assert main(["--home", home, "fill", original + "?source=feed", "--resume", "resume.docx"]) == 2
    assert "duplicate application" in capsys.readouterr().out
    assert not opened


def test_pasted_hosted_url_checks_the_saved_plan_before_filling(tmp_path, monkeypatch):
    home = with_resumes(tmp_path)
    link = "https://jobs.lever.co/acme/engineer"
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "engineer", "Engineer", "Acme", link)], datetime.now(timezone.utc))
    calls = []

    def checked(settings, url, details, resume, letter, handoff):
        calls.append((url, resume, letter))
        assert resume.read_bytes() == (tmp_path / resume.name).read_bytes()
        if letter:
            assert letter.read_bytes() == (tmp_path / letter.name).read_bytes()
        handoff({"status": "needs_input", "reason": "required_fields"})

    monkeypatch.setattr(lever_application, "run", checked)
    assert main(["--home", home, "fill", link + "/apply?source=test"]) == 0
    with Store(tmp_path / "hirejutsu.db") as store:
        assert store.application(2)["result"]["reason"] == "required_fields"
    (tmp_path / "applicant.yaml").write_text(DETAILS.replace("Asha", "Priya"), encoding="utf8")
    assert main(["--home", home, "fill", "2"]) == 1
    assert len(calls) == 1
    (tmp_path / "note.txt").write_text("For Acme", encoding="utf8")
    assert main(["--home", home, "fill", "2", "--resume", "platform.docx", "--cover-letter", "note.txt"]) == 0
    assert calls[1][1].name == "platform.docx" and calls[1][2].name == "note.txt"
    assert main(["--home", home, "fill", link.replace("acme", "other")]) == 0
    assert len(calls) == 3
    assert all(not resume.exists() and (letter is None or not letter.exists()) for _, resume, letter in calls)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.set_status(2, "applied")
    for target in (link, link + "/apply?gh_jid=unrelated"):
        assert main(["--home", home, "fill", target, "--resume", "resume.docx"]) == 2
    assert len(calls) == 3


def test_unverified_hosted_links_never_fall_back_to_direct_fill(tmp_path, monkeypatch):
    opened = fake_window(monkeypatch, embedded())
    home = make_home(tmp_path)
    for link in (
        "http://jobs.lever.co/acme/123",
        "https://jobs.lever.co/acme/123/other",
        "https://jobs.ashbyhq.com/acme/invalid",
        "https://boards.greenhouse.io/acme/jobs/invalid",
        "https://jobs.lever.co/acme/123/other?gh_jid=456",
    ):
        assert main(["--home", home, "fill", link]) == 2
    assert not opened


def test_a_number_has_to_be_a_saved_job_or_a_pick(tmp_path, capsys, monkeypatch):
    opened = fake_window(monkeypatch, embedded())
    home = with_resumes(tmp_path)
    assert main(["--home", home, "fill", "99"]) == 2
    assert "No job with id 99" in capsys.readouterr().out
    assert main(["--home", home, "fill", "-t", "1"]) == 2
    assert "hirejutsu run" in capsys.readouterr().out
    assert main(["--home", home, "fill", "-t", EMBEDDED]) == 2
    assert "With -t, give the number of one of today's picks" in capsys.readouterr().out
    assert opened == []


def test_a_saved_job_on_another_site_is_refused_with_its_link(tmp_path, capsys, monkeypatch):
    opened = fake_window(monkeypatch, embedded())
    home = make_home(tmp_path)
    job = Job("linkedin", "55", "Data Engineer", "Globex", "https://www.linkedin.com/jobs/view/55")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
    assert main(["--home", home, "fill", "1"]) == 2
    assert "https://www.linkedin.com/jobs/view/55 is not a job on Greenhouse, Lever, Ashby" in capsys.readouterr().out
    assert opened == []


def test_dump_saves_the_fields_of_the_form_without_their_values(tmp_path, capsys, monkeypatch):
    fake_window(monkeypatch, embedded())
    assert main(["--home", make_home(tmp_path), "fill", f"{EMBEDDED}&source=LinkedIn", "--dump"]) == 0
    saved = list((tmp_path / "logs").glob("greenhouse-*-form.json"))
    assert len(saved) == 1
    data = json.loads(saved[0].read_text(encoding="utf-8"))
    assert data["url"] == EMBEDDED.split("?")[0]
    assert data["fields"][0] == {
        "ids": ["name"], "label": "Full name", "type": "text", "required": True, "section": "", "entry": 0,
    }
    assert "Asha" not in saved[0].read_text(encoding="utf-8")
    assert f"Saved the fields of the form to {saved[0]}" in capsys.readouterr().out


WORKDAY = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Platform-Engineer_R1"


def test_a_workday_link_is_filled_step_by_step_by_the_workday_filler(tmp_path, capsys, monkeypatch):
    fields = [Field(1, ("legalName--firstName",), "Given Name(s)", required=True)]
    page = FakePage(fields, steps=["current step 2 of 3 My Information", "current step 3 of 3 Review"])
    opened = fake_window(monkeypatch, page)
    assert main(["--home", make_home(tmp_path), "fill", WORKDAY]) == 0
    out = capsys.readouterr().out
    assert (page.url, opened[0][1]) == (WORKDAY, False)
    assert "My Information: filled 1 field" in out
    assert "Check the page, then click Save and Continue yourself." in out
    assert "Filled 1 field on 1 step. Check the Review step and submit it yourself." in out


def test_workday_gets_the_tailored_resume_and_your_skills_but_no_cover_letter(tmp_path, capsys, monkeypatch):
    fields = [
        Field(1, ("file-upload-input-ref",), "Upload a file (5MB max)", "file", section="Resume/CV"),
        Field(2, ("skills",), "Type to Add Skills", "prompt", options=("Python", "Django")),
    ]
    page = FakePage(fields, steps=["current step 2 of 3 My Experience", "current step 3 of 3 Review"])
    fake_window(monkeypatch, page)
    home = with_resumes(tmp_path)
    job = Job("workday", "acme:R1", "Platform Engineer", "Acme", WORKDAY.replace("/en-US", ""))
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
    write_tailored(tmp_path, 2)
    assert main(["--home", home, "fill", WORKDAY, "--dump"]) == 0
    assert Path(page.value(1)).name == "Asha_Rao_Resume_Acme_2026-11-12.docx"
    assert page.value(2) == "Python, Django"
    out = capsys.readouterr().out
    assert "Resume: Asha_Rao_Resume_Acme_2026-11-12.docx, tailored for Acme" in out
    assert "no cover letter on Workday, so Asha_Rao_Cover_Note_Acme_2026-11-12.docx is left for you." in out
    assert len(list((tmp_path / "logs").glob("workday-*-my-experience.json"))) == 1


def test_fill_needs_applicant_details(tmp_path, capsys, monkeypatch):
    fake_window(monkeypatch, embedded())
    assert main(["--home", str(tmp_path), "fill", EMBEDDED]) == 1
    assert "hirejutsu applicant --edit" in capsys.readouterr().out


def test_without_playwright_you_are_told_how_to_get_it(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright", None)
    assert main(["--home", make_home(tmp_path), "fill", EMBEDDED]) == 2
    assert 'pip install -e ".[workday]"' in capsys.readouterr().out
