"""Playwright against local copies of Greenhouse, Lever and Ashby forms. Skipped without Playwright or Edge."""

from contextlib import ExitStack
from pathlib import Path

import pytest

from hirejutsu import browser
from hirejutsu.errors import HirejutsuError

PAGES = Path(__file__).parent / "fixtures" / "forms"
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
        "Name", "Email", "Phone Number", "Resume", "Current Company",
        "To help us with scheduling and time zones: where are you based?",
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
