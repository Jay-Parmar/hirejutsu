"""Hosted Greenhouse applications, served entirely from local fixtures."""

from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest

from hirejutsu import browser, greenhouse_application
from hirejutsu.applicant import Applicant
from hirejutsu.errors import HirejutsuError

URL = "https://job-boards.greenhouse.io/acme/jobs/4012345"
EU = "https://job-boards.eu.greenhouse.io/acme/jobs/4012345"
FIXTURES = Path(__file__).parent / "fixtures"
FORM = (FIXTURES / "forms" / "greenhouse.html").read_text(encoding="utf-8")
RESUME = FIXTURES / "resume.pdf"
DETAILS = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com",
                    address={"city": "Pune", "state": "Maharashtra", "country": "India"})


@pytest.mark.parametrize("link, expected", [
    (URL, URL),
    ("https://BOARDS.GREENHOUSE.IO/acme/jobs/4012345/?gh_src=abc#app", URL),
    (EU, EU),
    ("https://boards.eu.greenhouse.io/acme/jobs/4012345", EU),
    ("https://acme.com/careers?gh_jid=4012345", None),
    ("https://boards.greenhouse.io/embed/job_app?for=acme&token=4012345", None),
    ("https://boards.greenhouse.io.evil.example/acme/jobs/4012345", None),
    ("https://user@boards.greenhouse.io/acme/jobs/4012345", None),
    ("https://boards.greenhouse.io:443/acme/jobs/4012345", None),
    ("https://boards.greenhouse.io/acme%2Fother/jobs/4012345", None),
    ("https://boards.greenhouse.io/../jobs/4012345", None),
    ("http://boards.greenhouse.io/acme/jobs/4012345", None),
    (URL + "a", None),
    (URL + "/apply", None),
    (URL + "\n", None),
])
def test_target(link, expected):
    assert greenhouse_application.target(link) == expected


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    settings = {"browser": "msedge", "profile_folder": tmp_path / "browser"}
    with ExitStack() as stack:
        try:
            page = stack.enter_context(browser.open_window(settings, headless=True, form=True))
        except HirejutsuError as exc:
            pytest.skip(str(exc))

        @contextmanager
        def reuse(settings, form=False):
            assert form
            yield page

        page.context.set_offline(True)
        monkeypatch.setattr(browser, "open_window", reuse)
        monkeypatch.setattr(greenhouse_application, "FORM_WAIT", 0)
        yield page


def test_hosted_form_preserves_existing_values_and_leaves_questions_for_review(window, tmp_path):
    requests = []
    letter = tmp_path / "cover.pdf"
    letter.write_bytes(RESUME.read_bytes())

    def local(route):
        requests.append((route.request.url, route.request.method))
        if route.request.url == EU:
            route.fulfill(content_type="text/html", body=FORM.replace(
                'autocomplete="given-name" value=""', 'autocomplete="given-name" value="Already typed"'))
        elif route.request.url == EU.rsplit("/", 1)[0] + "/widgets.js":
            route.fulfill(content_type="application/javascript", path=FIXTURES / "forms" / "widgets.js")
        else:
            route.abort()

    window.context.route("**/*", local)
    window.tab.add_init_script("window.submitted = false; document.addEventListener('submit', event => {"
                               "event.preventDefault(); window.submitted = true; });")
    results = []

    def review(outcome):
        results.append(outcome)
        tab = window.tab
        assert tab.locator("#first_name").input_value() == "Already typed"
        assert tab.locator("#last_name").input_value() == DETAILS.last_name
        assert tab.locator("#email").input_value() == DETAILS.email
        assert tab.locator("#resume").evaluate("input => input.files[0].name") == RESUME.name
        assert tab.locator("#cover_letter").evaluate("input => input.files[0].name") == letter.name
        assert tab.locator(".select__single-value").all_text_contents() == ["India +91", "Pune, Maharashtra, India"]
        assert tab.locator("#question_106").input_value() == ""
        assert not tab.evaluate("window.submitted")
        tab.close()

    greenhouse_application.run({}, EU, DETAILS, RESUME, letter, review)
    outcome, = results
    assert outcome["status"] == "needs_input"
    assert outcome["reason"] == "required_fields"
    assert {item["id"] for item in outcome["questions"]} == {
        "question_103", "question_104", "question_106", "question_107",
    }
    assert requests.count((EU, "GET")) == 1
    assert all(method == "GET" for _, method in requests)


@pytest.mark.parametrize("change, other, reason", [
    ("redirect", URL.replace("acme", "other"), "unexpected_destination"),
    ("redirect", URL + "1", "unexpected_destination"),
    ("redirect", EU, "unexpected_destination"),
    ("action", URL.replace("acme", "other"), "unexpected_form_action"),
    ("action", URL + "1", "unexpected_form_action"),
    ("action", EU, "unexpected_form_action"),
    ("action", "https://example.org/acme/jobs/4012345", "unexpected_form_action"),
    ("iframe", URL + "?embedded=true", "form_unavailable"),
])
def test_unverified_form_is_untouched(window, change, other, reason, monkeypatch):
    if change == "redirect":
        # Playwright routing only intercepts the first request in an HTTP redirect chain.
        monkeypatch.setattr(greenhouse_application.GreenhousePage, "goto", lambda self, url: window.goto(other))

    def local(route):
        if route.request.url == URL:
            if change == "iframe":
                route.fulfill(content_type="text/html", body=f'<iframe src="{other}"></iframe>')
            else:
                route.fulfill(content_type="text/html", body=FORM.replace("/acme/jobs/4012345", other))
        elif route.request.url == other:
            route.fulfill(content_type="text/html", body=FORM)
        else:
            route.abort()

    window.context.route("**/*", local)
    results = []

    def review(outcome):
        results.append(outcome)
        frame = window.tab.frames[-1]
        assert frame.locator("#resume").input_value() == ""
        assert frame.locator("#email").input_value() == ""
        assert frame.locator("#first_name").input_value() == ""
        window.tab.close()

    greenhouse_application.run({}, URL, DETAILS, RESUME, None, review)
    status = "needs_user" if change == "iframe" else "blocked"
    assert results == [{"status": status, "reason": reason, "filled": 0, "questions": []}]


def test_simple_form_is_ready_for_review(window):
    form = FORM.split('<div class="application--questions"><hr>')[0] + '<button type="submit">Submit</button></form>'
    window.context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=form)
                         if route.request.url == URL else route.abort())
    details = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com")
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("#first_name").input_value() == details.first_name
        window.tab.close()

    greenhouse_application.run({}, URL, details, RESUME, None, review)
    assert results == [{"status": "ready_for_review", "reason": "form_filled", "filled": 4, "questions": []}]


def test_a_changed_form_action_stops_further_writes(window):
    form = FORM.replace('id="resume"', 'id="resume" onchange="this.form.action += 1"')
    window.context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=form)
                         if route.request.url == URL else route.abort())
    results = []

    def review(outcome):
        results.append(outcome)
        assert window.tab.locator("#resume").evaluate("input => input.files[0].name") == RESUME.name
        assert window.tab.locator("#first_name").input_value() == ""
        assert window.tab.locator("#email").input_value() == ""
        window.tab.close()

    greenhouse_application.run({}, URL, DETAILS, RESUME, None, review)
    outcome, = results
    assert outcome["status"] == "blocked"
    assert outcome["reason"] == "unexpected_form_action"
