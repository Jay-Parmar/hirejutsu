"""Hosted Ashby applications served from local fixtures."""

from contextlib import contextmanager
from pathlib import Path

import pytest

from hirejutsu import ashby_application, browser
from hirejutsu.applicant import Applicant, ConfirmedAnswer

HOST = "https://jobs.ashbyhq.com"
JOB = "1a7e12f6-efb9-4a72-9137-a3c409689abb"
POSTING = f"{HOST}/acme/{JOB}"
URL = POSTING + "/application"
FIXTURES = Path(__file__).parent / "fixtures"
FORM = (FIXTURES / "forms" / "ashby.html").read_text(encoding="utf-8")
RESUME = FIXTURES / "resume.pdf"
LOCATION = "0bc9b7bd-1b60-49cf-9ac9-bc7838c27f27"
DETAILS = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com", phone="9876543210",
                    answers={"needs_sponsorship": "No", "willing_to_relocate": "Yes"},
                    confirmed_answers=[ConfirmedAnswer(
                        POSTING, "Are you authorized to work in the United States?", "Yes", "2025-01-01", "United States"
                    )])


@pytest.mark.parametrize("link", [POSTING, URL, URL + "/", POSTING + "/?utm_source=test#job"])
def test_target(link):
    assert ashby_application.target(link) == URL


@pytest.mark.parametrize("board", ["mistral.ai", "hippocratic%20ai", "Acme-Research"])
def test_preserve_board_name(board):
    link = f"{HOST}/{board}/{JOB}"
    assert ashby_application.target(link) == link + "/application"


@pytest.mark.parametrize("link", [
    POSTING.replace("https:", "http:"),
    POSTING.replace(".com", ".com.example.org"),
    POSTING.replace("jobs.", "user@jobs."),
    POSTING.replace(".com", ".com:443"),
    POSTING.replace("acme", "acme%2Fother"),
    POSTING.replace("acme", ".."),
    POSTING.replace(JOB, "data"),
    POSTING + "a",
    POSTING + "/apply",
    URL + "/preview",
    URL + "\n",
])
def test_unrecognized_target(link):
    assert ashby_application.target(link) is None


@pytest.fixture(scope="module")
def edge():
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as driver:
        try:
            instance = driver.chromium.launch(channel="msedge", headless=True)
        except api.Error as exc:
            pytest.skip(str(exc))
        yield instance
        instance.close()


@pytest.fixture
def window(edge, monkeypatch):
    context = edge.new_context()
    context.set_offline(True)
    context.set_default_timeout(browser.TIMEOUT)
    context.new_page()
    page = browser.FormPage(context, browser.playwright().Error)

    @contextmanager
    def reuse(settings, form=False):
        assert form
        yield page

    monkeypatch.setattr(browser, "open_window", reuse)
    monkeypatch.setattr(ashby_application, "FORM_WAIT", 0)
    try:
        yield page
    finally:
        context.close()


def run(window, form, inspect, letter=None):
    requests = []

    def local(route):
        requests.append((route.request.method, route.request.url))
        if route.request.url == URL:
            route.fulfill(content_type="text/html", body=form)
        elif route.request.url == POSTING + "/widgets.js":
            route.fulfill(content_type="application/javascript", path=FIXTURES / "forms" / "widgets.js")
        else:
            route.abort()

    window.context.route("**/*", local)
    results = []

    def review(result):
        results.append(result)
        tab = window.tab
        assert tab.evaluate("document.body.dataset.submitted") is None
        assert tab.locator(".ashby-application-form-autofill-input-root input").input_value() == ""
        inspect(tab)
        tab.close()

    ashby_application.run({}, POSTING, DETAILS, RESUME, letter, review)
    assert all(method == "GET" for method, _ in requests)
    outcome, = results
    return outcome


def test_runner_respects_prefilled_values_and_reports_unanswered_questions(window, tmp_path):
    letter = tmp_path / "cover.txt"
    letter.write_text("A note for Acme.", encoding="utf-8")
    form = FORM.replace('type="email" class="ashby-application-form-input-text" value=""',
                        'type="email" value="ASHA@example.com"')

    def inspect(tab):
        assert tab.locator("#_systemfield_resume").evaluate("input => input.files[0].name") == RESUME.name
        assert tab.locator("#_systemfield_name").input_value() == DETAILS.name
        assert tab.locator("#_systemfield_email").input_value() == "ASHA@example.com"
        assert tab.locator('button[aria-pressed="true"]').all_text_contents() == ["Yes"]
        assert tab.locator("#entry_61842ff9-labeled-radio-0").is_checked()
        assert tab.locator("textarea").input_value() == "A note for Acme."
        assert tab.locator(".ashby-survey-form-container :checked").count() == 0
        assert tab.locator(f'[id="{LOCATION}"]').input_value() == ""

    outcome = run(window, form, inspect, letter)
    assert (outcome["status"], outcome["reason"]) == ("needs_input", "required_fields")
    location, sponsorship = outcome["questions"]
    assert location == {"id": LOCATION, "kind": "text",
                        "label": "To help us with scheduling and time zones: where are you based?"}
    assert "sponsorship" in sponsorship["label"] and sponsorship["options"] == ["Yes", "No"]


@pytest.mark.parametrize("invalid", [False, True])
def test_native_validation_before_review(window, invalid):
    form = FORM.replace(f'id="{LOCATION}" type="text" class="ashby-application-form-input-text" value=""',
                        f'id="{LOCATION}" type="text" value="Pune"')
    form = form.replace('aria-pressed="false" data-option="no"', 'aria-pressed="true" data-option="no"')
    if invalid:
        form = form.replace('type="email"', 'type="email" pattern="[^@]+@acme[.]example"')

    def inspect(tab):
        assert tab.locator("#_systemfield_email").input_value() == DETAILS.email

    outcome = run(window, form, inspect)
    if invalid:
        assert (outcome["status"], outcome["reason"]) == ("needs_input", "invalid_fields")
        assert outcome["questions"] == [{"id": "_systemfield_email", "label": "Email", "kind": "text"}]
    else:
        assert (outcome["status"], outcome["questions"]) == ("ready_for_review", [])


@pytest.mark.parametrize("change, reason", [
    ("tenant", "unexpected_destination"),
    ("job", "unexpected_destination"),
    ("posting", "unexpected_destination"),
    ("second container", "form_unavailable"),
    ("form owner", "unexpected_form_action"),
    ("identity", "unrecognized_form"),
    ("resume path", "unrecognized_resume_field"),
    ("resume", "unrecognized_resume_field"),
])
def test_unverified_application_is_left_empty(window, change, reason):
    destinations = {"tenant": URL.replace("acme", "other"), "job": URL.replace("1a7e", "2b7e"), "posting": POSTING}
    if change in destinations:
        # Simulate the landing page without following an HTTP redirect outside Playwright routing.
        form = FORM + f"<script>history.replaceState(null, '', '{destinations[change]}')</script>"
    elif change == "second container":
        form = FORM + '<div class="ashby-application-form-container"></div>'
    elif change == "form owner":
        form = FORM.replace('id="_systemfield_resume"', 'id="_systemfield_resume" form="other"')
        form += '<form id="other" action="https://example.org/"></form>'
    elif change == "identity":
        form = FORM.replace("_systemfield_name", "unknown")
    elif change == "resume path":
        form = FORM.replace('data-field-path="_systemfield_resume"', 'data-field-path="unknown"')
    else:
        form = FORM.replace("_systemfield_resume", "unknown")

    def inspect(tab):
        assert tab.locator(".ashby-application-form-input-file input").input_value() == ""
        assert tab.locator('input[type="text"]').first.input_value() == ""
        assert tab.locator("#_systemfield_email").input_value() == ""

    outcome = run(window, form, inspect)
    assert outcome["status"] in ("blocked", "needs_user")
    assert outcome["reason"] == reason


def test_a_yes_button_marked_for_submission_is_never_clicked(window):
    form = FORM.replace('data-option="yes"', 'type="submit" data-option="yes"', 1)

    def inspect(tab):
        assert tab.locator('button[aria-pressed="true"]').count() == 0

    outcome = run(window, form, inspect)
    assert (outcome["status"], outcome["reason"]) == ("blocked", "unexpected_form_action")


def test_changed_destination_after_upload_stops_further_writes(window):
    form = FORM.replace('id="_systemfield_resume"', '''id="_systemfield_resume"
        onchange="history.replaceState(null, '', '/other')"''')

    def inspect(tab):
        assert tab.locator("#_systemfield_resume").evaluate("input => input.files[0].name") == RESUME.name
        assert tab.locator("#_systemfield_name").input_value() == ""
        assert tab.locator("#_systemfield_email").input_value() == ""

    outcome = run(window, form, inspect)
    assert (outcome["status"], outcome["reason"]) == ("blocked", "unexpected_destination")
