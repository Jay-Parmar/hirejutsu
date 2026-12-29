"""Fill a verified hosted application and hand the live form back for review."""

import re
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from . import browser
from .applicant import Applicant
from .errors import HirejutsuError
from .fill import RESUME, fill_form
from .forms import PAUSE, Field, WindowClosed, best_option, fillable, place_option, settle, words
from .resume import read_text


class Handoff(Exception):
    """The page changed or could not be verified for automatic filling."""


class VerifiedPage(browser.FormPage):
    """A form pinned to one tab and its main frame on the chosen application URL."""

    system: str
    identity_fields: set[str]
    form_selector = "form#application-form"
    resume_id: str | None = None

    def matches(self, link: str) -> bool:
        """Check a page or form action against the chosen posting."""
        raise NotImplementedError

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
        if not self.matches(self.tab.url):
            raise Handoff("unexpected_destination")

    def call(self, do):
        self.verify_destination()
        return super().call(do)

    def find_form(self, tab) -> list[dict]:
        """Read only the application form in the verified top-level document."""
        frame = tab.main_frame
        form = frame.locator(self.form_selector)
        if form.count() != 1:
            return []
        self.verify_form(form)
        rows = frame.evaluate(browser.script(self.reader), ["fields", None])
        self.frame = frame
        return rows

    def verify_form(self, form) -> None:
        if not self.matches(form.evaluate("form => form.action")):
            raise Handoff("unexpected_form_action")

    def control(self, kind: str, index: int):
        """Resolve an element in this document so a later navigation cannot retarget the write."""
        self.verify_destination()
        element = super().control(kind, index).element_handle()
        self.verify_destination()
        self.verify_control(element, kind)
        return element

    def verify_control(self, element, kind: str) -> None:
        allowed = element.evaluate("""element => {
            const form = element.closest('form#application-form');
            if (!form || (element.form && element.form !== form)) return null;
            if (element.type === 'submit' || element.type === 'image') return null;
            return form.action;
        }""")
        if not allowed or not self.matches(allowed):
            raise Handoff("unexpected_form_action")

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
        refs = self.call(lambda tab: tab.main_frame.locator(self.form_selector).evaluate("""form => {
            const invalid = new Set();
            const controls = form.elements ?? form.querySelectorAll("input, select, textarea");
            for (const control of controls) {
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


def fill_for_review(page: VerifiedPage, details: Applicant, resume: Path, letter: Path | None,
                    form_wait: int) -> dict:
    if not page.until(page.fields, form_wait):
        return result("needs_user", "form_unavailable")
    settle(page)
    fields = page.fields()
    ids = {name for field in fields if field.kind == "text" for name in field.ids}
    if not page.identity_fields <= ids:
        return result("needs_user", "unrecognized_form")
    files = resume_fields(fields)
    if len(files) != 1 or (page.resume_id and page.resume_id not in files[0].ids):
        return result("needs_user", "unrecognized_resume_field")
    if files[0].value:
        return result("needs_input", "existing_resume")
    cover_text = ""
    if letter:
        try:
            cover_text = read_text(letter).strip()
        except HirejutsuError:
            pass
    report = fill_form(page, page.system, details, resume, letter, cover_text)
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


def run(settings: dict, expected: str | None, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None], page_type: type[VerifiedPage], form_wait: int) -> None:
    """Fill once and report the result before waiting for review."""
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
            page = page_type(window, expected)
            page.goto(expected)
            outcome = fill_for_review(page, details, resume, letter, form_wait)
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
