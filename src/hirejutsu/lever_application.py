"""Fill a verified Lever application and hand the live form back for review."""

import re
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

from . import browser
from .applicant import Applicant
from .errors import HirejutsuError
from .fill import LEVER_HOSTS, RESUME, fill_form
from .forms import PAUSE, Field, WindowClosed, best_option, fillable, place_option, settle, words
from .resume import read_text

POSTING = re.compile(r"/([a-zA-Z0-9][a-zA-Z0-9_-]*)/([a-zA-Z0-9][a-zA-Z0-9_-]*)(?:/apply)?/?")
FORM_WAIT = 10


def target(link: str) -> str | None:
    """The HTTPS apply URL for a posting on Lever's US or EU job board."""
    if re.search(r"[\s\x00-\x1f\x7f\\]", link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    if url.scheme != "https" or url.netloc.lower() not in LEVER_HOSTS:
        return None
    found = POSTING.fullmatch(url.path)
    if found is None:
        return None
    return f"https://{url.netloc.lower()}/{found[1]}/{found[2]}/apply"


def at_application(link: str, expected: str) -> bool:
    """True only on the actual apply page for the selected posting."""
    return target(link) == expected and urlsplit(link).path.rstrip("/").endswith("/apply")


class Handoff(Exception):
    """The page changed or could not be verified for automatic filling."""


class LeverPage(browser.FormPage):
    """A form pinned to one tab and its main frame on the chosen application URL."""

    def __init__(self, window: browser.FormPage, url: str):
        super().__init__(window.context, window.error)
        self.application_tab = window.tab
        self.expected_url = url

    @property
    def tab(self):
        if self.application_tab.is_closed():
            raise WindowClosed
        return self.application_tab

    def verify_destination(self) -> None:
        if not at_application(self.tab.url, self.expected_url):
            raise Handoff("unexpected_destination")

    def call(self, do):
        self.verify_destination()
        return super().call(do)

    def find_form(self, tab) -> list[dict]:
        """Read only the Lever form in the verified top-level document."""
        frame = tab.main_frame
        form = frame.locator("form#application-form")
        if form.count() != 1:
            return []
        action = form.evaluate("form => form.action")
        if not at_application(action, self.expected_url):
            raise Handoff("unexpected_form_action")
        rows = frame.evaluate(browser.script(self.reader), ["fields", None])
        self.frame = frame
        return rows

    def control(self, kind: str, index: int):
        """Resolve an element in this document so a later navigation cannot retarget the write."""
        self.verify_destination()
        element = super().control(kind, index).element_handle()
        self.verify_destination()
        allowed = element.evaluate("""element => {
            const form = element.closest('form#application-form');
            if (!form || element.type === 'submit' || element.type === 'image') return null;
            return form.action;
        }""")
        if not allowed or not at_application(allowed, self.expected_url):
            raise Handoff("unexpected_form_action")
        return element

    def blur(self, control) -> None:
        control.evaluate("element => element.blur()")

    def type_search(self, control, value: str) -> None:
        control.type(value)

    def fill(self, field: Field, value: str) -> bool:
        """Re-resolve the unambiguous empty field and check the page accepted the write."""
        matches = [current for current in self.fields() if same_field(field, current)]
        if len(matches) != 1:
            return False
        current = matches[0]
        if not fillable(current) or not unambiguous_choice(current, value) or not super().fill(current, value):
            return False
        found = [current for current in self.fields() if same_field(field, current)]
        return len(found) == 1 and accepted(found[0], value)

    def invalid_fields(self) -> list[Field]:
        """Visible controls that fail native validation, without submitting the form."""
        fields = {str(field.ref): field for field in self.fields()}
        if not fields:
            raise Handoff("form_changed")
        refs = self.call(lambda tab: tab.main_frame.locator("form#application-form").evaluate("""form => {
            const invalid = new Set();
            for (const control of form.elements) {
                if (!control.willValidate || control.validity.valid) continue;
                const box = control.closest('[data-hirejutsu-field]');
                if ((box || control).getClientRects().length) {
                    invalid.add(box?.getAttribute('data-hirejutsu-field') ?? null);
                }
            }
            return [...invalid];
        }"""))
        self.verify_destination()
        if refs is None:
            raise Handoff("form_changed")
        unknown = Field(-1, label="Unrecognized invalid field", kind="unknown", required=True)
        return [fields.get(ref, unknown) for ref in refs]


def same_field(wanted: Field, current: Field) -> bool:
    return wanted.kind == current.kind and (
        bool(set(wanted.ids).intersection(current.ids))
        or bool(wanted.label and wanted.label.casefold() == current.label.casefold())
    )


def accepted(field: Field, value: str) -> bool:
    if field.kind == "file":
        return field.value == Path(value).name
    if field.kind in ("select", "radio", "checkbox", "checkboxes"):
        return best_option(value, [field.value]) == 0 or place_option(value, [field.value]) == 0
    return field.value == value.strip()


def unambiguous_choice(field: Field, value: str) -> bool:
    if not field.options:
        return True
    wanted = words(value)
    options = [words(option) for option in field.options]
    exact = options.count(wanted)
    return exact == 1 or (exact == 0 and sum(option.startswith(wanted + " ") for option in options) == 1)


def resume_fields(fields: list[Field]) -> list[Field]:
    return [
        field for field in fields if field.kind == "file"
        and (set(field.ids).intersection(RESUME) or re.match(r"resume|cv", field.label, re.IGNORECASE))
    ]


def result(status: str, reason: str, filled: int = 0, questions: list | None = None) -> dict:
    return {"status": status, "reason": reason, "filled": filled, "questions": questions or []}


def fill_for_review(page: LeverPage, details: Applicant, resume: Path, letter: Path | None) -> dict:
    if not page.until(page.fields, FORM_WAIT):
        return result("needs_user", "form_unavailable")
    settle(page)
    fields = page.fields()
    ids = {name for field in fields if field.kind == "text" for name in field.ids}
    if not {"name", "email"} <= ids:
        return result("needs_user", "unrecognized_form")
    files = resume_fields(fields)
    if len(files) != 1:
        return result("needs_user", "unrecognized_resume_field")
    if files[0].value:
        return result("needs_input", "existing_resume")
    cover_text = ""
    if letter:
        try:
            cover_text = read_text(letter).strip()
        except HirejutsuError:
            pass
    report = fill_form(page, "lever", details, resume, letter, cover_text)
    missing = {field.ref: field for field in report.left if field.required}
    invalid = [field for field in page.invalid_fields() if field.ref not in missing]
    questions = [
        {"id": (field.ids[0] if field.ids else f"field-{field.ref}")[:100],
         "label": field.label[:250], "kind": field.kind}
        for field in [*missing.values(), *invalid]
    ]
    filled = len(report.filled)
    if (files[0].label, resume.name) not in report.filled:
        return result("needs_input", "resume_needs_review", filled, questions)
    if letter and not any(value == letter.name or (cover_text and value == cover_text)
                          for _, value in report.filled[1:]):
        return result("needs_input", "cover_letter_needs_review", filled, questions)
    if invalid:
        return result("needs_input", "invalid_fields", filled, questions)
    if questions:
        return result("needs_input", "required_fields", filled, questions)
    return result("ready_for_review", "form_filled", filled)


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Run the Lever playbook once and report its result before waiting for review."""
    expected = target(url)
    if expected is None:
        handoff(result("blocked", "unsupported_target"))
        return
    with ExitStack() as stack:
        try:
            window = stack.enter_context(browser.open_window(settings, form=True))
        except HirejutsuError:
            handoff(result("blocked", "browser_unavailable"))
            return
        try:
            page = LeverPage(window, expected)
            page.goto(expected)
            outcome = fill_for_review(page, details, resume, letter)
        except WindowClosed:
            outcome = result("needs_user", "window_closed_before_review")
        except Handoff as exc:
            outcome = result("blocked", str(exc))
        except HirejutsuError:
            outcome = result("blocked", "navigation_failed")
        handoff(outcome)
        if outcome["status"] in ("ready_for_review", "needs_input", "needs_user"):
            try:
                while True:
                    window.wait(PAUSE)
            except WindowClosed:
                pass
