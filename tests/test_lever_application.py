"""The application runner respects the posting and hands off a checked Lever form."""

from contextlib import ExitStack, contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document

from hirejutsu import browser, lever_application
from hirejutsu.applicant import Applicant, Position
from hirejutsu.errors import HirejutsuError
from hirejutsu.forms import Field
from hirejutsu.verified_application import question


URL = "https://jobs.lever.co/acme/posting/apply"
FIXTURES = Path(__file__).parent / "fixtures"
DETAILS = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com")
RESUME = FIXTURES / "resume.pdf"
FORM = """\
<form id="application-form" method="post">
  <div class="application-question"><label for="resume">Resume/CV</label>
    <input type="file" name="resume" id="resume" required></div>
  <div class="application-question"><label for="full">Full name</label>
    <input name="name" id="full" required></div>
  <div class="application-question"><label for="email">Email</label>
    <input name="email" id="email" type="email" required></div>
  <button type="submit">Submit application</button>
</form>"""


@pytest.mark.parametrize("link, expected", [
    ("https://JOBS.LEVER.CO/acme/posting/?utm_source=test#overview", URL),
    ("https://jobs.eu.lever.co/acme/posting/apply/", "https://jobs.eu.lever.co/acme/posting/apply"),
    ("http://jobs.lever.co/acme/posting", None),
    ("https://jobs.lever.co.example.org/acme/posting", None),
    ("https://name@jobs.lever.co/acme/posting", None),
    ("https://jobs.lever.co:999/acme/posting", None),
    ("https://jobs.lever.co/acme/a%2Fb/apply", None),
    ("https://jobs.lever.co/acme/posting/status", None),
    ("https://jobs.lever.co/acme/../apply", None),
])
def test_target(link, expected):
    assert lever_application.target(link) == expected


def test_the_runner_reports_unsupported_targets_without_opening_a_browser(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Opened the browser for an unsupported URL")

    monkeypatch.setattr(browser, "open_window", unexpected)
    results = []
    lever_application.run({}, "https://example.org/acme/posting", DETAILS, RESUME, None, results.append)
    assert results == [{"status": "blocked", "reason": "unsupported_target", "filled": 0, "questions": []}]


def test_closing_while_the_runner_waits_for_the_form_is_a_handoff(monkeypatch):
    class BrowserClosed(Exception):
        pass

    class ClosingTab:
        url = URL
        closed = False
        main_frame = SimpleNamespace(locator=lambda selector: SimpleNamespace(count=lambda: 0))

        def goto(self, url, timeout):
            self.url = url

        def is_closed(self):
            return self.closed

        def wait_for_timeout(self, milliseconds):
            self.closed = True
            raise BrowserClosed("closed during the wait")

    @contextmanager
    def window(settings, form):
        yield browser.FormPage(SimpleNamespace(pages=[ClosingTab()]), BrowserClosed)

    monkeypatch.setattr(browser, "open_window", window)
    results = []
    lever_application.run({}, URL, DETAILS, RESUME, None, results.append)
    assert results == [{"status": "needs_user", "reason": "window_closed_before_review", "filled": 0, "questions": []}]


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    options = {"browser": "msedge", "profile_folder": tmp_path / "browser"}
    with ExitStack() as stack:
        try:
            page = stack.enter_context(browser.open_window(options, headless=True, form=True))
        except HirejutsuError as exc:
            pytest.skip(str(exc))

        @contextmanager
        def reuse(settings, form=False):
            assert form
            yield page

        page.context.set_offline(True)
        monkeypatch.setattr(browser, "open_window", reuse)
        monkeypatch.setattr(lever_application, "FORM_WAIT", 0)
        yield page


def test_runner_fills_and_reports_review_ready_in_the_open_window(window):
    requests = []

    def local(route):
        requests.append((route.request.url, route.request.method))
        if route.request.url == URL:
            route.fulfill(content_type="text/html", body=FORM)
        else:
            route.abort()

    window.context.route("**/*", local)
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("#full").input_value() == DETAILS.name
        assert window.tab.locator("#email").input_value() == DETAILS.email
        assert window.tab.locator("#resume").evaluate("input => input.files[0].name") == RESUME.name
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, None, review)
    assert results == [{"status": "ready_for_review", "reason": "form_filled", "filled": 3, "questions": []}]
    assert (URL, "GET") in requests
    assert all(method == "GET" for _, method in requests)


@pytest.mark.parametrize("change, reason", [
    ("document.querySelector('#resume').value = ''", "resume_needs_review"),
    ("""const data = new DataTransfer();
        data.items.add(new File(['other contents'], 'resume.pdf'));
        document.querySelector('#resume').files = data.files;""", "resume_needs_review"),
    ("document.querySelector('#comments').value = 'Replaced'", "cover_letter_needs_review"),
])
def test_final_review_detects_edits_to_earlier_fields(window, change, reason, tmp_path):
    letter = tmp_path / "cover.txt"
    letter.write_text("My note for Acme.", encoding="utf-8")
    form = FORM.replace('<button type="submit">', """
        <div class="application-additional"><textarea id="comments" name="comments"></textarea></div>
        <button type="submit">""")
    form += f"""<script>
        document.querySelector('#email').addEventListener('blur', () => {{ {change} }});
        document.querySelector('form').onsubmit = () => {{ window.submitted = true; return false; }};
    </script>"""
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        assert not window.tab.evaluate("window.submitted")
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, letter, review)
    outcome, = results
    assert (outcome["status"], outcome["reason"], outcome["filled"]) == ("needs_input", reason, 3)
    assert "Someone else" not in str(outcome)
    assert "Replaced" not in str(outcome)


@pytest.mark.parametrize("change, reason", [
    ("this.form.replaceWith(this.form.cloneNode(true))", "form_changed"),
    ("document.querySelector('#full').closest('div').remove()", "form_changed"),
    ("document.querySelector('#email').setAttribute('form', 'other')", "unexpected_form_action"),
])
def test_changing_the_form_after_upload_stops_contact_writes(window, change, reason):
    form = FORM + f"""<form id="other"></form><script>
        document.querySelector('#resume').onchange = function () {{ {change} }};
    </script>"""
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        if "remove()" in change:
            assert not window.tab.locator("#full").count()
        else:
            assert window.tab.locator("#full").input_value() == ""
        assert window.tab.locator("#email").input_value() == ""
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, None, review)
    assert results == [{"status": "blocked", "reason": reason, "filled": 0, "questions": []}]


@pytest.mark.parametrize("name, email", [
    ("Asha Rao", "asha+other@example.com"),
    ("Asha Roy", "asha@example.com"),
])
def test_another_applicants_identity_stops_the_runner_before_upload(window, name, email):
    form = FORM.replace('id="full"', f'id="full" value="{name}"').replace('id="email"', f'id="email" value="{email}"')
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("#resume").input_value() == ""
        assert window.tab.locator("#full").input_value() == name
        assert window.tab.locator("#email").input_value() == email
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, None, review)
    assert results == [{"status": "needs_user", "reason": "identity_mismatch", "filled": 0, "questions": []}]


@pytest.mark.parametrize("trigger", ["resume", "email"])
def test_a_changed_applicant_stops_later_writes_before_handling_questions(window, trigger):
    form = FORM.replace("<button", """
        <div class="application-question"><label>Phone<input name="phone"></label></div>
        <div class="application-question"><label>Why us?<textarea required></textarea></label></div>
        <button""")
    form += f"""<script>
        const trigger = document.getElementById("{trigger}");
        trigger.onchange = () => document.getElementById("email").value = "another@example.org";
    </script>"""
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        if trigger == "resume":
            assert not window.tab.locator("#full").input_value()
        assert not window.tab.locator('[name="phone"]').input_value()
        window.tab.close()

    lever_application.run({}, URL, replace(DETAILS, phone="9876543210"), RESUME, None, review)
    assert results == [{"status": "needs_user", "reason": "identity_mismatch", "filled": 0, "questions": []}]


def test_required_custom_field_is_a_question_and_an_existing_value_is_preserved(window):
    form = FORM.replace('id="full" required', 'id="full" value="ASHA   Rao" required').replace(
        '<button type="submit">',
        '<div class="application-question"><label for="writing">Why this role?</label>'
        '<textarea id="writing" name="writing" maxlength="140" required></textarea></div><button type="submit">',
    )
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("#full").input_value() == "ASHA   Rao"
        assert window.tab.locator("#writing").input_value() == ""
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, None, review)
    assert results == [{"status": "needs_input", "reason": "required_fields", "filled": 2,
                        "questions": [{"id": "writing", "label": "Why this role?",
                                       "kind": "textarea", "max_length": 140}]}]


def test_question_options_are_bounded_and_never_include_the_current_value():
    field = Field(1, ("choices",), "Experience?", "select", value="private", options=("A", "B"))
    assert question(field) == {"id": "choices", "label": "Experience?", "kind": "select", "options": ["A", "B"]}
    for options in (("x" * 121,), ("x",) * 33):
        item = question(replace(field, options=options))
        assert item["truncated"] and "options" not in item
    assert question(replace(field, label="?" * 251))["truncated"]


@pytest.mark.parametrize("reason", ["invalid_fields", "cover_letter_needs_review"])
def test_runner_leaves_an_invalid_value_or_unplaced_cover_letter_for_review(window, reason):
    details = replace(DETAILS, email="unqualified-email") if reason == "invalid_fields" else DETAILS
    letter = RESUME if reason == "cover_letter_needs_review" else None
    window.context.route("**/*", lambda route: route.fulfill(body=FORM, content_type="text/html")
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        window.tab.close()

    lever_application.run({}, URL, details, RESUME, letter, review)
    questions = [{"id": "email", "label": "Email", "kind": "text"}] if reason == "invalid_fields" else []
    assert results == [{"status": "needs_input", "reason": reason, "filled": 3, "questions": questions}]


def test_runner_uses_the_lever_widgets_and_leaves_consent_and_custom_fields_for_review(window, tmp_path):
    details = replace(DETAILS, first_name="Asha R.", phone="9876543210", phone_code="+91",
                      address={"city": "Pune", "state": "Maharashtra", "country": "India"},
                      work=[Position("Engineer", "Acme")],
                      answers={"authorized_to_work": "Yes", "notice_period": "30 days"})
    letter = tmp_path / "cover.docx"
    document = Document()
    document.add_paragraph("Dear Acme, I am writing about your Backend Engineer position.")
    document.save(letter)

    def local(route):
        if route.request.url == URL:
            route.fulfill(content_type="text/html", path=FIXTURES / "forms" / "lever.html")
        elif route.request.url == URL.rsplit("/", 1)[0] + "/widgets.js":
            route.fulfill(content_type="application/javascript", path=FIXTURES / "forms" / "widgets.js")
        else:
            route.abort()

    window.context.route("**/*", local)
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator('[name="name"]').input_value() == "Asha R. Rao"
        assert window.tab.locator('[name="phone"]').input_value() == "+91 9876543210"
        assert window.tab.locator('[name="location"]').input_value() == "Pune, Maharashtra, India"
        assert not window.tab.locator('[name="consent[store]"]').is_checked()
        assert window.tab.locator("textarea.card-field-input").first.input_value() == ""
        assert window.tab.locator('input[type="file"]').evaluate_all(
            "fields => fields.map(field => field.files[0].name)") == [RESUME.name, letter.name]
        window.tab.close()

    lever_application.run({}, URL, details, RESUME, letter, review)
    outcome, = results
    assert outcome["status"] == "needs_input"
    assert outcome["reason"] == "required_fields"
    assert any(question["kind"] == "text" and "citizen" in question["label"] for question in outcome["questions"])
    assert any(question["kind"] == "checkbox" for question in outcome["questions"])


@pytest.mark.parametrize("reason", ["unexpected_form_action", "unexpected_destination", "form_unavailable"])
def test_runner_hands_off_when_the_form_is_not_for_the_verified_posting(window, reason, monkeypatch):
    other = "https://jobs.lever.co/acme/other/apply"

    if reason == "unexpected_destination":
        # Keep the landing page intercepted even when the posting changes.
        monkeypatch.setattr(lever_application.LeverPage, "goto", lambda self, url: window.goto(other))

    def local(route):
        if route.request.url == URL:
            if reason == "form_unavailable":
                route.fulfill(content_type="text/html", body=f'<iframe src="{other}"></iframe>')
            else:
                body = FORM.replace('method="post"', f'method="post" action="{other}"')
                route.fulfill(content_type="text/html", body=body)
        elif route.request.url == other:
            route.fulfill(content_type="text/html", body=FORM)
        else:
            route.abort()

    window.context.route("**/*", local)
    results = []

    def review(outcome):
        results.append(outcome)
        for frame in window.tab.frames:
            resume = frame.locator("#resume")
            if resume.count():
                assert resume.input_value() == ""
                assert frame.locator("#email").input_value() == ""
        window.tab.close()

    lever_application.run({}, URL, DETAILS, RESUME, None, review)
    status = "needs_user" if reason == "form_unavailable" else "blocked"
    assert results == [{"status": status, "reason": reason, "filled": 0, "questions": []}]


def test_sensitive_questions_without_confirmed_answers_keep_the_form_in_review(window):
    questions = [
        "Are you authorized to work in India?", "Are you authorized to work in the United States?",
        "Are you able to work without sponsorship?", "Do you require visa sponsorship?",
        "What is your expected annual salary (USD)?", "What is your expected monthly salary (INR)?",
        "What is your earliest start date?",
    ]
    select = '<select required><option value=""></option><option>Yes</option><option>No</option></select>'
    form = FORM.replace("<button", "".join(
        f'<div class="application-question"><label>{label}</label>'
        f'{select if i < 4 else "<input required>"}</div>' for i, label in enumerate(questions)
    ) + "<button")
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    details = replace(DETAILS, answers={"authorized_to_work": "Yes", "needs_sponsorship": "No",
                                        "expected_salary": "50000", "notice_period": "30 days"})
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("select, input:not([name])").evaluate_all(
            "items => items.map(item => item.value)") == [""] * 7
        window.tab.close()

    lever_application.run({}, URL, details, RESUME, None, review)
    outcome, = results
    assert (outcome["status"], outcome["filled"]) == ("needs_input", 3)
    assert [item["label"] for item in outcome["questions"]] == questions
    assert outcome["questions"][0]["options"] == ["Yes", "No"]


@pytest.mark.parametrize("mismatch", [True, False])
def test_pasted_links_verify_the_account_before_raw_uploads(window, tmp_path, monkeypatch, mismatch):
    from hirejutsu.cli import main
    from hirejutsu.forms import WindowClosed

    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n")
    form = FORM.replace('id="email"', 'id="email" value="other@example.com"') if mismatch else FORM
    window.context.route("**/*", lambda route: route.fulfill(body=form, content_type="text/html")
                         if route.request.url == URL else route.abort())
    inspected = []

    def close(seconds):
        inspected.append(True)
        assert window.tab.locator("#resume").evaluate("input => input.files.length") == int(not mismatch)
        assert window.tab.locator("#full").input_value() == ("" if mismatch else "Asha Rao")
        window.tab.close()
        raise WindowClosed

    monkeypatch.setattr(window, "wait", close)
    assert main(["--home", str(tmp_path), "fill", URL, "--resume", str(RESUME), "--dump"]) == int(mismatch)
    assert inspected == [True]
    dumps = list((tmp_path / "logs").glob("lever-*-form.json"))
    assert len(dumps) == int(not mismatch)
    if dumps:
        assert "asha@example.com" not in dumps[0].read_text(encoding="utf8")
