"""Synthetic native forms, served only by offline browser routes."""

from contextlib import contextmanager
from pathlib import Path

import pytest

from hirejutsu import board_application, browser, forms
from hirejutsu.applicant import Applicant
from hirejutsu.app import App
from hirejutsu.agent_fixture import capture
from hirejutsu.agent_common import AgentError
from test_ashby_application import edge
from test_board_targets import BOARDS, PAGES, POSTINGS
from test_board_workflow import board_home, configure

FIXTURES = Path(__file__).parent / "fixtures"
RESUME = FIXTURES / "resume.pdf"
DETAILS = Applicant(first_name="Asha", last_name="Rao", email="asha@example.com", phone="9876543210")
FORMS = {key: (FIXTURES / "forms" / f"{key}.html").read_text(encoding="utf-8") for key in BOARDS}
FORM = FORMS["workable"]


@pytest.fixture
def window(edge, monkeypatch):
    context = edge.new_context(service_workers="block")
    context.set_offline(True)
    context.set_default_timeout(browser.TIMEOUT)
    context.new_page()
    window = browser.FormPage(context, browser.playwright().Error)

    @contextmanager
    def reuse(settings, form=False):
        assert form
        yield window

    monkeypatch.setattr(browser, "open_window", reuse)
    monkeypatch.setattr(board_application, "FORM_WAIT", 0)
    monkeypatch.setattr(forms, "PAUSE", 0.05)
    try:
        yield window
    finally:
        context.close()


@pytest.mark.parametrize("portal", BOARDS)
def test_fixture_uses_the_same_board_allowlist(window, board_home, portal):
    index = list(BOARDS).index(portal) + 1
    window.context.route("**/*", lambda route: route.fulfill(content_type="text/html", body=FORMS[portal])
                         if route.request.url == PAGES[portal] else route.abort())
    app = App(board_home)
    with app.store:
        data = capture(app, index)
        assert data["portal"] == portal
        assert "resume" in [row["role"] for row in data["fields"]]
        assert window.tab.locator("input[type=email]").input_value() == ""
        assert window.tab.locator("input[type=file]").input_value() == ""
    configure(board_home, {})
    app = App(board_home)
    with app.store, pytest.raises(AgentError, match="unsupported_portal"):
        capture(app, index)


def run(window, form, portal="workable", letter=None):
    requests = []
    state = {}
    monitor = """<script>
      window.writes = [];
      window.submitted = false;
      document.addEventListener('input', e => writes.push(e.target.name), true);
      document.addEventListener('submit', e => { e.preventDefault(); submitted = true; }, true);
    </script>"""

    def local(route):
        requests.append((route.request.method, route.request.url))
        if route.request.url == PAGES[portal]:
            route.fulfill(content_type="text/html", body=monitor + form)
        else:
            route.abort()

    def review(result):
        tab = window.tab
        assert not tab.evaluate("window.submitted")
        state.update(result=result, writes=tab.evaluate("window.writes"))
        state["uploads"] = tab.evaluate("Array.from(document.querySelectorAll('input[type=file]'), i => i.files.length)")
        state["values"] = tab.evaluate("""() => Object.fromEntries(
            [...document.querySelectorAll('input, textarea')].map(i => [i.name, i.files ? i.files[0]?.name : i.value])
        )""")
        tab.close()

    window.context.route("**/*", local)
    board_application.run({"playbooks": BOARDS}, POSTINGS[portal], DETAILS, RESUME, letter, review)
    assert requests and all(method == "GET" for method, _ in requests)
    return state


@pytest.mark.parametrize("portal", BOARDS)
def test_pinned_form_fills_identity_before_upload_and_never_submits(window, portal):
    state = run(window, FORMS[portal], portal)
    assert state["result"]["status"] == "ready_for_review"
    values = state["values"]
    if portal == "recruitee":
        assert values["candidate[name]"] == DETAILS.name
        assert values["candidate[email]"] == DETAILS.email
        assert values["candidate[phone]"] == DETAILS.phone
        assert state["writes"][-1] == "candidate[cv]"
    else:
        assert values["email"] == DETAILS.email
        assert {DETAILS.first_name, DETAILS.last_name, DETAILS.phone} <= set(values.values())
        assert state["writes"][-1] == "resume"
    assert values[state["writes"][-1]] == RESUME.name


def test_native_question_waits_for_a_review_and_keeps_prefilled_values(window, tmp_path):
    letter = tmp_path / "letter.txt"
    letter.write_text("Acme note", encoding="utf-8")
    form = FORM.replace('type="email"', 'type="email" value="ASHA@example.com"')
    form = form.replace("<button", """
        <label>Why this team?<textarea name="questions[42]" maxlength="600" required></textarea></label>
        <button""")
    state = run(window, form, letter=letter)
    assert state["values"]["email"] == "ASHA@example.com"
    assert "email" not in state["writes"]
    assert state["values"]["cover_letter"] == "Acme note"
    assert state["values"]["questions[42]"] == ""
    assert state["result"]["reason"] == "required_fields"
    assert state["result"]["questions"] == [
        {"id": "questions[42]", "label": "Why this team?", "kind": "textarea", "max_length": 600}
    ]


@pytest.mark.parametrize("before, after, reason", [
    ("method=\"post\"", "method=\"get\"", "unexpected_form_action"),
    ("action=", "data-action=", "unexpected_form_action"),
    ("/acme/", "/another/", "unexpected_form_action"),
    ("/AbC/", "/abc/", "unexpected_form_action"),
    ("/apply/", "/apply/?job=other", "unexpected_form_action"),
    ("/acme/", "https://apply.workable.com.example.org/acme/", "unexpected_form_action"),
    ("<button", '<button formaction="https://example.org/"', "unexpected_form_action"),
    ('name="email"', 'name="email" form="other"', "unexpected_form_action"),
    ("</form>", "</form><form></form>", "unexpected_form_action"),
    ("</form>", "</form><iframe></iframe>", "unexpected_form_action"),
    ("</form>", "<input type=password></form>", "unrecognized_form"),
    ("</form>", "<input type=hidden name=job value=broken></form>", "unrecognized_form"),
    ("</form>", '<label>CV<input name="resume" type="file"></label></form>', "unrecognized_form"),
    ("First name", "Manager name", "unrecognized_form"),
    ('name="firstname"', 'name="firstname" hidden', "unrecognized_form"),
    ('name="firstname"', 'name="firstName"', "unrecognized_form"),
    ('name="email"', 'name="email" value="other@example.com"', "identity_mismatch"),
    ("Submit application", "Continue", "unrecognized_form"),
])
def test_unknown_forms_get_no_edits_or_uploads(window, before, after, reason):
    assert before in FORM
    state = run(window, FORM.replace(before, after))
    assert state["result"]["reason"] == reason
    assert state["writes"] == []
    assert not any(state["uploads"])


@pytest.mark.parametrize("change, reason", [
    ("form.action = '/acme/j/AbC/apply/?job=2'", "unexpected_form_action"),
    ("form.email.value = 'other@example.com'", "identity_mismatch"),
    ("form.resume.name = 'somethingElse'", "form_changed"),
    ("form.resume.replaceWith(form.resume.cloneNode())", "form_changed"),
    ("form.phone.required = true", "form_changed"),
    ("form.cover_letter.maxLength = 10", "form_changed"),
    ("form.replaceWith(form.cloneNode(true))", "form_changed"),
    ("history.replaceState(null, '', '/acme/j/other/apply/')", "unexpected_destination"),
])
def test_mid_fill_changes_stop_before_next_write_or_upload(window, change, reason):
    form = FORM + """<script>
      const form = document.forms[0];
      form.firstname.addEventListener('input', () => { """ + change + """ });
    </script>"""
    state = run(window, form)
    assert state["result"]["reason"] == reason
    assert state["writes"] == ["firstname"]
    assert not any(state["uploads"])


def test_a_rejected_email_stops_the_resume_upload(window):
    form = FORM.replace('type="email"', 'type="email" pattern=".+@company[.]example"')
    state = run(window, form)
    assert state["result"]["reason"] == "invalid_fields"
    assert not any(state["uploads"])


@pytest.mark.parametrize("portal", BOARDS)
def test_each_playbook_stays_on_the_selected_application_page(window, portal):
    script = """<script>history.replaceState(null, '', '/other/role')</script>"""
    state = run(window, FORMS[portal] + script, portal)
    assert state["result"]["reason"] == "unexpected_destination"
    assert not state["writes"]


def test_an_existing_file_requires_manual_review_before_editing(window):
    form = FORM + """<script>
      const transfer = new DataTransfer();
      transfer.items.add(new File(["earlier"], "existing.pdf"));
      document.forms[0].resume.files = transfer.files;
    </script>"""
    state = run(window, form)
    assert state["result"]["reason"] == "existing_resume"
    assert state["values"]["resume"] == "existing.pdf"
    assert not state["writes"]


def test_removed_board_never_opens_the_browser(monkeypatch):
    monkeypatch.setattr(browser, "open_window", lambda *a, **kw: pytest.fail("opened browser"))
    results = []
    board_application.run({}, PAGES["workable"], DETAILS, RESUME, None, results.append)
    assert results[0]["reason"] == "unsupported_target"
