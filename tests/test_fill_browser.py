"""Playwright against local copies of Greenhouse, Lever and Ashby forms. Skipped without Playwright or Edge."""

from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import pytest

from hirejutsu import browser
from hirejutsu.applicant import Applicant, Position
from hirejutsu.errors import HirejutsuError
from hirejutsu.fill import fill_form

PAGES = Path(__file__).parent / "fixtures" / "forms"
DETAILS = Applicant(
    first_name="Asha",
    last_name="Rao",
    email="asha@example.com",
    phone="9876543210",
    phone_code="+91",
    address={"city": "Pune", "state": "Maharashtra", "country": "India"},
    links={
        "linkedin": "https://www.linkedin.com/in/asha", "github": "https://github.com/asha",
        "portfolio": "https://asha.dev",
    },
    work=[Position("Backend Engineer", "Acme", "Pune", "2021-04")],
    answers={
        "authorized_to_work": "Yes", "needs_sponsorship": "No", "willing_to_relocate": "Yes",
        "notice_period": "30 days", "gender": "Female", "ethnicity": "Asian",
    },
)
BASED = "To help us with scheduling and time zones: where are you based?"
ADDRESS = 'What is the address from which you plan on working? If you would need to relocate, please type "relocating".'
SPONSORSHIP = (
    "Do you now or will you in the future require work visa sponsorship from us (for example, H-1B, F-1, etc.)?"
)


def only_local_files(route):
    """Nothing in these tests may come from the internet."""
    if route.request.url.startswith("file:"):
        route.continue_()
    else:
        route.abort()


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    settings = {"browser": "msedge", "profile_folder": tmp_path_factory.mktemp("browser"), "max_skills": 10}
    with ExitStack() as stack:
        try:
            page = stack.enter_context(browser.open_window(settings, headless=True, form=True))
        except HirejutsuError as exc:
            pytest.skip(str(exc))
        page.context.route("**/*", only_local_files)
        yield page


def open_page(window, name: str):
    """One of the test pages, in a fresh tab."""
    old = list(window.context.pages)
    window.context.new_page()
    for tab in old:
        tab.close()
    window.goto((PAGES / name).as_uri())
    return window


def by_label(window) -> dict:
    return {field.label: field for field in window.fields()}


def test_a_page_without_a_form_has_no_fields(window):
    assert open_page(window, "../workday/questions.html").fields() == []


def test_greenhouse_fields_are_read_with_their_ids_labels_and_kinds(window):
    fields = by_label(open_page(window, "greenhouse.html"))
    assert {label: (field.ids, field.kind) for label, field in fields.items()} == {
        "First Name": (("first_name",), "text"),
        "Last Name": (("last_name",), "text"),
        "Preferred First Name": (("preferred_name",), "text"),
        "Email": (("email",), "text"),
        "Country": (("country",), "select"),
        "Phone": (("phone",), "text"),
        "Location (City)": (("candidate-location",), "select"),
        "Resume/CV": (("resume",), "file"),
        "Cover Letter": (("cover_letter",), "file"),
        "LinkedIn Profile": (("question_101",), "text"),
        "Website": (("question_102",), "text"),
        "Will you now or in the future require visa sponsorship?": (("question_103",), "select"),
        "Are you open to relocation for this role?": (("question_104",), "select"),
        ADDRESS: (("question_105",), "text"),
        "Why Acme?": (("question_106",), "textarea"),
        "Agreement to Arbitrate": (("question_107",), "select"),
        "Gender": (("gender",), "select"),
        "Are you Hispanic/Latino?": (("hispanic_ethnicity",), "select"),
        "Veteran Status": (("veteran_status",), "select"),
        "Disability Status": (("disability_status",), "select"),
    }
    assert [label for label, field in fields.items() if field.required] == [
        "First Name", "Last Name", "Email", "Will you now or in the future require visa sponsorship?",
        "Are you open to relocation for this role?", "Why Acme?", "Agreement to Arbitrate",
    ]
    assert (fields["First Name"].value, fields["First Name"].section) == ("", "")
    assert fields["Gender"].section == "Voluntary Self-Identification"


def test_lever_fields_are_read_with_their_choices(window):
    fields = by_label(open_page(window, "lever.html"))
    assert list(fields) == [
        "Resume/CV", "Full name", "Pronouns", "Email", "Phone", "Current location", "Current company", "LinkedIn URL",
        "Twitter URL", "GitHub URL", "Portfolio URL", "Other website", "Please Upload a Cover Letter",
        "Please tell us what interested you to apply to Acme", "Are you legally authorized to work in India?",
        "What is your notice period?", "If you answered no above, which country are you a citizen of?",
        "Add a cover letter or anything else you want to share.", "Gender", "Race", "Veteran status",
        "I agree that Acme may keep my data for future job openings",
    ]
    resume = fields["Resume/CV"]
    assert (resume.ids, resume.kind, resume.required) == (("resume-upload-input", "resume"), "file", True)
    assert (fields["Full name"].ids, fields["Full name"].section) == (("name",), "Submit your application")
    pronouns = fields["Pronouns"]
    assert (pronouns.kind, pronouns.options) == ("checkboxes", ("He/him", "She/her", "They/them", "Use name only"))
    place = fields["Current location"]
    assert (place.ids, place.kind) == (("location-input", "location"), "select")
    assert fields["LinkedIn URL"].ids == ("urls[LinkedIn]",)
    assert fields["Please Upload a Cover Letter"].kind == "file"
    authorized = fields["Are you legally authorized to work in India?"]
    assert (authorized.kind, authorized.options, authorized.required) == ("radio", ("yes", "no"), True)
    notice = fields["What is your notice period?"]
    assert (notice.kind, notice.options) == ("select", ("Immediately", "30 days", "60 days"))
    comments = fields["Add a cover letter or anything else you want to share."]
    assert (comments.ids, comments.kind) == (("comments",), "textarea")
    gender = fields["Gender"]
    assert (gender.ids, gender.options) == (("eeo[gender]",), ("Male", "Female", "Decline to self-identify"))
    consent = fields["I agree that Acme may keep my data for future job openings"]
    assert (consent.kind, consent.required) == ("checkbox", True)


def test_ashby_fields_are_read_with_their_yes_and_no_buttons(window):
    fields = by_label(open_page(window, "ashby.html"))
    assert list(fields) == [
        "Name", "Email", "Phone Number", "Resume", "Current Company", BASED,
        "Are you authorized to work in the United States?", SPONSORSHIP,
        "Are you open to relocating to Pune for this hybrid role?", "Linkedin Profile", "Portfolio or other website",
        "Additional Information", "Gender", "Race", "Veteran Status",
    ]
    assert (fields["Name"].ids, fields["Name"].required, fields["Name"].section) == (
        ("_systemfield_name",), True, "Your Information",
    )
    assert (fields["Resume"].ids, fields["Resume"].kind) == (("_systemfield_resume",), "file")
    authorized = fields["Are you authorized to work in the United States?"]
    assert (authorized.kind, authorized.options, authorized.required) == ("radio", ("Yes", "No"), True)
    relocate = fields["Are you open to relocating to Pune for this hybrid role?"]
    assert relocate.ids == ("61842ff9-38e6-4b9a-92d9-982272ea20df", "entry_61842ff9")
    assert relocate.options[0] == "Yes, I am open to relocation"
    assert (fields["Current Company"].required, fields["Gender"].required) == (False, False)
    assert fields["Gender"].ids == ("_systemfield_eeoc_gender", "survey__systemfield_eeoc_gender")


def test_an_ashby_form_is_filled_in_the_browser(window):
    page = open_page(window, "ashby.html")
    report = fill_form(page, "ashby", DETAILS)
    assert {field.label: field.value for field in page.fields()} == {
        "Name": "Asha Rao", "Email": "asha@example.com", "Phone Number": "+91 9876543210", "Resume": "",
        "Current Company": "Acme", BASED: "", "Are you authorized to work in the United States?": "",
        SPONSORSHIP: "", "Are you open to relocating to Pune for this hybrid role?": "Yes, I am open to relocation",
        "Linkedin Profile": "https://www.linkedin.com/in/asha", "Portfolio or other website": "https://asha.dev",
        "Additional Information": "", "Gender": "Female", "Race": "Asian (Not Hispanic or Latino)",
        "Veteran Status": "",
    }
    assert [field.label for field in report.left] == [
        "Resume", BASED, "Are you authorized to work in the United States?", SPONSORSHIP,
        "Additional Information", "Veteran Status",
    ]


def test_a_greenhouse_form_is_filled_in_the_browser(window):
    page = open_page(window, "greenhouse.html")
    report = fill_form(page, "greenhouse", replace(DETAILS, answers={**DETAILS.answers, "disability": "No"}))
    assert {field.label: field.value for field in page.fields()} == {
        "First Name": "Asha", "Last Name": "Rao", "Preferred First Name": "", "Email": "asha@example.com",
        "Country": "India +91", "Phone": "9876543210", "Location (City)": "Pune, Maharashtra, India",
        "Resume/CV": "", "Cover Letter": "", "LinkedIn Profile": "https://www.linkedin.com/in/asha",
        "Website": "https://asha.dev", "Will you now or in the future require visa sponsorship?": "",
        "Are you open to relocation for this role?": "Yes", ADDRESS: "", "Why Acme?": "", "Agreement to Arbitrate": "",
        "Gender": "Female", "Are you Hispanic/Latino?": "", "Veteran Status": "",
        "Disability Status": "No, I do not have a disability and have not had one in the past",
    }
    assert [field.label for field in report.left] == [
        "Preferred First Name", "Resume/CV", "Cover Letter", "Will you now or in the future require visa sponsorship?",
        ADDRESS, "Why Acme?", "Agreement to Arbitrate",
        "Are you Hispanic/Latino?", "Veteran Status",
    ]
    assert window.tab.evaluate("document.body.dataset.submitted") is None


def test_an_option_is_picked_in_the_list_of_its_own_box(window):
    page = open_page(window, "greenhouse.html")
    # Another list on the page that shows the same answer.
    other = "<ul role=listbox><li role=option>No</li></ul>"
    window.tab.evaluate(f"document.body.insertAdjacentHTML('afterbegin', '{other}')")
    assert page.fill(by_label(page)["Will you now or in the future require visa sponsorship?"], "No")
    assert by_label(page)["Will you now or in the future require visa sponsorship?"].value == "No"


def test_a_box_with_no_option_for_your_answer_is_left_empty(window, monkeypatch):
    monkeypatch.setattr(browser, "OPTIONS_WAIT", 1)
    page = open_page(window, "greenhouse.html")
    fill_form(page, "greenhouse", Applicant(answers={"gender": "Nonbinary"}))
    assert by_label(page)["Gender"].value == ""
    assert window.tab.evaluate("document.getElementById('gender').value") == ""


def test_dropdowns_and_radio_buttons_are_answered_on_lever(window):
    page = open_page(window, "lever.html")
    fill_form(page, "lever", DETAILS)
    fields = by_label(page)
    assert fields["Are you legally authorized to work in India?"].value == ""
    assert fields["What is your notice period?"].value == "30 days"
    assert (fields["Gender"].value, fields["Race"].value) == ("Female", "Asian (Not Hispanic or Latino)")
    assert (fields["Veteran status"].value, fields["Pronouns"].value) == ("", "")


def test_your_place_is_picked_from_the_places_lever_finds(window):
    page = open_page(window, "lever.html")
    fill_form(page, "lever", replace(DETAILS, address={"city": "Pune", "country": "India"}))
    assert by_label(page)["Current location"].value == "Pune, Maharashtra, India"
    picked = window.tab.evaluate("document.getElementById('selected-location').value")
    assert picked == '{"name":"Pune, Maharashtra, India"}'


def test_a_place_lever_does_not_find_is_left_empty(window, monkeypatch):
    monkeypatch.setattr(browser, "OPTIONS_WAIT", 1)
    page = open_page(window, "lever.html")
    fill_form(page, "lever", replace(DETAILS, address={"city": "Mysuru", "country": "India"}))
    assert by_label(page)["Current location"].value == ""


def files(folder) -> tuple[Path, Path]:
    """A resume and a cover letter to upload."""
    resume, letter = folder / "resume.pdf", folder / "Asha_Rao_Cover_Note_Acme_2026-11-12.docx"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    letter.write_bytes(b"PK")
    return resume, letter


def test_a_lever_form_is_filled_once_lever_has_read_the_resume(window, tmp_path):
    resume, letter = files(tmp_path)
    page = open_page(window, "lever.html")
    report = fill_form(page, "lever", DETAILS, resume=resume, cover_letter=letter, cover_text="Dear Hiring Manager")
    assert {field.label: field.value for field in page.fields()} == {
        "Resume/CV": "resume.pdf", "Full name": "Asha R. Rao", "Pronouns": "", "Email": "asha@example.com",
        "Phone": "+91 9876543210", "Current location": "Pune, Maharashtra, India", "Current company": "Acme",
        "LinkedIn URL": "https://www.linkedin.com/in/asha", "Twitter URL": "", "GitHub URL": "https://github.com/asha",
        "Portfolio URL": "https://asha.dev", "Other website": "", "Please Upload a Cover Letter": letter.name,
        "Please tell us what interested you to apply to Acme": "",
        "Are you legally authorized to work in India?": "", "What is your notice period?": "30 days",
        "If you answered no above, which country are you a citizen of?": "",
        "Add a cover letter or anything else you want to share.": "", "Gender": "Female",
        "Race": "Asian (Not Hispanic or Latino)", "Veteran status": "",
        "I agree that Acme may keep my data for future job openings": "",
    }
    assert report.filled[:2] == [("Resume/CV", "resume.pdf"), ("Please Upload a Cover Letter", letter.name)]
    # Lever filled in the name it read in the resume, so it is kept.
    assert "Full name" not in [label for label, _ in report.filled]
    assert [field.label for field in report.left] == [
        "Pronouns", "Twitter URL", "Other website", "Please tell us what interested you to apply to Acme",
        "Are you legally authorized to work in India?", "If you answered no above, which country are you a citizen of?",
        "Add a cover letter or anything else you want to share.", "Veteran status",
        "I agree that Acme may keep my data for future job openings",
    ]


def test_the_resume_and_cover_letter_are_uploaded_on_greenhouse(window, tmp_path):
    resume, letter = files(tmp_path)
    page = open_page(window, "greenhouse.html")
    report = fill_form(page, "greenhouse", Applicant(), resume=resume, cover_letter=letter)
    assert report.filled == [("Resume/CV", "resume.pdf"), ("Cover Letter", letter.name)]
    fields = by_label(page)
    assert (fields["Resume/CV"].value, fields["Cover Letter"].value) == ("resume.pdf", letter.name)


def test_ashby_gets_the_resume_in_its_own_box_and_the_cover_letter_as_text(window, tmp_path):
    resume, letter = files(tmp_path)
    note = "Dear Hiring Manager,\n\nI would like to apply for the Backend Engineer role at Acme."
    page = open_page(window, "ashby.html")
    fill_form(page, "ashby", Applicant(), resume=resume, cover_letter=letter, cover_text=note)
    fields = by_label(page)
    assert (fields["Resume"].value, fields["Additional Information"].value) == ("resume.pdf", note)
    autofill = "document.querySelector('.ashby-application-form-autofill-input-root input').files.length"
    assert window.tab.evaluate(autofill) == 0


def test_a_greenhouse_form_in_a_frame_of_a_company_page_is_filled(window, tmp_path):
    resume, _ = files(tmp_path)
    page = open_page(window, "company.html")
    report = fill_form(page, "greenhouse", DETAILS, resume=resume)
    fields = by_label(page)
    assert [fields[label].value for label in ("First Name", "Country", "Location (City)", "Resume/CV", "Gender")] == [
        "Asha", "India +91", "Pune, Maharashtra, India", "resume.pdf", "Female",
    ]
    assert fields["Will you now or in the future require visa sponsorship?"].value == ""
    assert len(report.filled) == 11


def test_nothing_is_agreed_to_and_nothing_is_sent(window):
    page = open_page(window, "lever.html")
    fill_form(page, "lever", DETAILS)
    assert by_label(page)["I agree that Acme may keep my data for future job openings"].value == ""
    assert window.tab.evaluate("document.body.dataset.submitted") is None
