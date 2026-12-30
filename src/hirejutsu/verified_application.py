"""Fill a verified hosted application and hand the live form back for review."""

import hashlib
import re
from dataclasses import dataclass
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from . import browser
from .applicant import Applicant
from .form_fixture import describe, encode
from .errors import HirejutsuError
from .fill import ANYTHING_ELSE, COVER_LETTER, RESUME, contact, fill_form
from .forms import PAUSE, Field, Report, WindowClosed, best_option, dump_fields, fillable, place_option, settle, words
from .resume import read_text


class Handoff(Exception):
    """The page changed or could not be verified for automatic filling."""


class ManualReview(Handoff):
    """Stop filling and leave the selected posting open."""


class VerifiedPage(browser.FormPage):
    """A form pinned to one tab and its main frame on the chosen application URL."""

    system: str
    identity_fields: set[str]
    form_selector = "form#application-form"
    resume_id: str | None = None
    fixture: bytes | None = None

    def check_fixture(self, fields: list[Field]) -> None:
        if self.fixture is not None and self.fixture != encode(describe(self.system, fields)):
            raise Handoff("form_changed")

    def matches(self, link: str) -> bool:
        """Check a page or form action against the chosen posting."""
        raise NotImplementedError

    def __init__(self, window: browser.FormPage, url: str):
        super().__init__(window.context, window.error)
        self.application_tab = window.tab
        self.expected_url = url
        self.form = None
        self.form_settings = None
        self.expected_identity: dict[str, str] = {}
        self.review_fields: list[Field] = []
        self.answer_sources: list[dict] = []
        self.written: list[tuple[Field, str]] = []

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
        settings = form.evaluate("""form => {
            if (!form.isConnected || typeof form.action !== "string") return null;
            if (form.target && form.target !== "_self") return null;
            if (document.querySelector("base[target]")) return null;
            if (form.querySelector("[formaction], [formtarget], [formmethod], [formenctype]")) return null;
            for (const control of document.querySelectorAll("input[form], select[form], textarea[form], button[form]")) {
                if (form.contains(control) !== (control.form === form)) return null;
            }
            const url = new URL(form.action);
            if (url.search || url.hash) return null;
            return [form.action, form.target, form.method, form.enctype];
        }""")
        if not settings or not self.matches(settings[0]) or (self.form_settings and settings != self.form_settings):
            raise Handoff("unexpected_form_action")
        self.form_settings = settings

    def pin_form(self) -> None:
        self.form = self.call(lambda tab: tab.main_frame.locator(self.form_selector).element_handle())
        if self.form is None:
            raise Handoff("form_changed")

    def control(self, kind: str, index: int):
        """Resolve an element in this document so a later navigation cannot retarget the write."""
        self.verify_destination()
        element = super().control(kind, index).element_handle()
        self.verify_destination()
        if not self.form.evaluate("(form, element) => form.isConnected && form.contains(element)", element):
            raise Handoff("form_changed")
        self.verify_control(element, kind)
        return element

    def verify_control(self, element, kind: str) -> None:
        self.verify_form(self.form)
        allowed = element.evaluate("""element => {
            const form = element.closest('form#application-form');
            const control = element.matches('label') ? element.control : element;
            if (!form || !control || !form.contains(control) || (control.form && control.form !== form)) return null;
            if (['submit', 'image', 'password'].includes(control.type)) return null;
            return form.action;
        }""")
        if not allowed or not self.matches(allowed):
            raise Handoff("unexpected_form_action")

    def blur(self, control) -> None:
        control.evaluate("element => element.blur()")

    def type_search(self, control, value: str) -> None:
        control.type(value)

    def checked_fields(self, *, complete: bool = False) -> list[Field]:
        """Check the pinned form and applicant again after the portal processes each write."""
        fields = self.fields()
        self.check_fixture(fields)
        if not self.call(lambda tab: self.form.evaluate("form => form.isConnected")):
            raise Handoff("form_changed")
        current = identity(fields, self.identity_fields)
        if not current or (complete and any(not field.value for field in current.values())):
            raise Handoff("form_changed")
        if not matches_identity(current, self.expected_identity):
            raise Handoff("identity_mismatch")
        return fields

    def upload(self, control, field: Field, value: str) -> bool:
        super().upload(control, field, value)
        if self.run("busy") is not False:
            raise Handoff("form_changed")
        return True

    def fill_fields(self, details: Applicant, resume: Path, letter: Path | None, cover_text: str) -> Report:
        return fill_form(self, self.system, details, resume, letter, cover_text)

    def fill(self, field: Field, value: str) -> bool:
        """Re-resolve the unambiguous empty field and check the page accepted the write."""
        current = resolve(field, self.checked_fields())
        if current != field:
            return False
        if not fillable(current) or not unambiguous_choice(current, value) or not super().fill(current, value):
            return False
        found = resolve(field, self.checked_fields())
        if not found or not accepted(found, value):
            return False
        self.written.append((found, value))
        return True

    def retained(self, fields: list[Field]) -> list[Field]:
        """Return writes still present after the page has processed the last answer."""
        kept = []
        for field, value in self.written:
            current = resolve(field, fields)
            if not current or current.value != field.value:
                continue
            if field.kind == "file" and not self.matches_upload(current, Path(value)):
                continue
            kept.append(current)
        return kept

    def matches_upload(self, field: Field, path: Path) -> bool:
        """A displayed filename can outlive the actual file selection."""
        digest = self.call(lambda tab: self.control("control", field.ref).evaluate("""async input => {
            if (input.files?.length !== 1) return null;
            const file = input.files[0];
            const hash = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
            if (!input.isConnected || input.files[0] !== file) return null;
            return Array.from(new Uint8Array(hash));
        }"""))
        try:
            return digest is not None and digest == list(hashlib.sha256(path.read_bytes()).digest())
        except OSError:
            return False

    def invalid_fields(self, snapshot: list[Field]) -> list[Field]:
        """Visible controls that fail native validation, without submitting the form."""
        fields = {str(field.ref): field for field in snapshot}
        if not fields:
            raise Handoff("form_changed")
        refs = self.call(lambda tab: self.form.evaluate("""form => {
            if (!form.isConnected) return null;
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


def resolve(wanted: Field, fields: list[Field]) -> Field | None:
    """A label alone cannot identify a field that has changed IDs."""
    matches = [field for field in fields if field.kind == wanted.kind and (
        set(wanted.ids).intersection(field.ids)
        or (wanted.label and wanted.label.casefold() == field.label.casefold())
    )]
    if len(matches) == 1 and matches[0].ids == wanted.ids:
        return matches[0]
    return None


def identity(fields: list[Field], names: set[str]) -> dict[str, Field]:
    found = {}
    for field in fields:
        keys = names.intersection(field.ids)
        if not keys or field.kind != "text":
            continue
        if len(keys) > 1 or keys.intersection(found):
            return {}
        found[keys.pop()] = field
    return found if found.keys() == names else {}


def matches_identity(fields: dict[str, Field], expected: dict[str, str]) -> bool:
    """Allow case and whitespace differences without ignoring punctuation."""
    return all(not field.value or field.value.casefold().split() == expected[key].casefold().split()
               for key, field in fields.items())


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


def question(field: Field) -> dict:
    """Describe an unanswered field without copying its current value."""
    key = field.ids[0] if field.ids else f"field-{field.ref}"
    item = {"id": key[:100], "label": field.label[:250], "kind": field.kind}
    if len(key) > 100 or len(field.label) > 250:
        item["truncated"] = True
    if field.options:
        if len(field.options) > 32 or any(len(option) > 120 for option in field.options):
            item["truncated"] = True
        else:
            item["options"] = list(field.options)
    if field.max_length is not None:
        item["max_length"] = field.max_length
    return item


def fill_for_review(page: VerifiedPage, details: Applicant, resume: Path, letter: Path | None,
                    form_wait: int) -> dict:
    if not page.until(page.fields, form_wait):
        return result("needs_user", "form_unavailable")
    settle(page)
    page.pin_form()
    fields = page.fields()
    page.check_fixture(fields)
    original = identity(fields, page.identity_fields)
    if not original:
        return result("needs_user", "unrecognized_form")
    expected = {key: want.value for want in contact(details) for key in want.ids}
    page.expected_identity = expected
    if not matches_identity(original, expected):
        return result("needs_user", "identity_mismatch")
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
    try:
        report = page.fill_fields(details, resume, letter, cover_text)
        page.answer_sources = report.answer_sources
        settle(page)
        fields = page.checked_fields()
    except Handoff as exc:
        if str(exc) == "identity_mismatch":
            return result("needs_user", "identity_mismatch")
        raise
    kept = page.retained(fields)
    missing = {field.ref: field for field in fields if field.required and not field.value}
    invalid = [field for field in page.invalid_fields(fields) if field.ref not in missing]
    questions = [question(field) for field in [*missing.values(), *invalid]]
    filled = len(kept)
    uploads = resume_fields(fields)
    if len(uploads) != 1 or uploads[0] not in kept or resolve(files[0], uploads) is None:
        return result("needs_input", "resume_needs_review", filled, questions)
    if letter and not any(
        (field.kind == "file" and field != uploads[0] and field.value == letter.name)
        or (field.kind in ("text", "textarea") and field.value == cover_text
            and ("comments" in field.ids or re.match(f"{COVER_LETTER}|{ANYTHING_ELSE}", field.label, re.IGNORECASE)))
        for field in kept
    ):
        return result("needs_input", "cover_letter_needs_review", filled, questions)
    if invalid:
        return result("needs_input", "invalid_fields", filled, questions)
    if questions:
        page.review_fields = list(missing.values())
        return result("needs_input", "required_fields", filled, questions)
    final = identity(fields, page.identity_fields)
    if not final or not matches_identity(final, expected) or not all(field.value for field in final.values()):
        return result("needs_input", "form_changed", filled)
    if fields != page.checked_fields(complete=True) or filled != len(page.written):
        return result("needs_input", "form_changed", filled)
    return result("ready_for_review", "form_filled", filled)


@dataclass
class Review:
    """Publish a handoff and take approved answers from the same browser session."""

    publish: Callable[[dict], None]
    approved: Callable[[VerifiedPage], dict | None]

    def __call__(self, outcome: dict) -> None:
        self.publish(outcome)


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
            page.fixture = settings.get("fixture")
            page.goto(expected)
            outcome = fill_for_review(page, details, resume, letter, form_wait)
            if settings.get("dump_folder") and outcome["status"] in ("ready_for_review", "needs_input"):
                dump_fields(page, page.system, "form", expected, settings["dump_folder"])
        except WindowClosed:
            outcome = result("needs_user", "window_closed_before_review")
        except ManualReview as exc:
            outcome = result("needs_user", str(exc))
        except Handoff as exc:
            outcome = result("blocked", str(exc))
        except HirejutsuError:
            outcome = result("blocked", "navigation_failed")

        def publish(data: dict) -> None:
            if data["reason"] in ("form_filled", "required_fields") and page.answer_sources:
                data["answer_sources"] = page.answer_sources
            handoff(data)

        publish(outcome)
        if outcome["status"] in ("ready_for_review", "needs_input", "needs_user"):
            try:
                while True:
                    window.wait(PAUSE)
                    if isinstance(handoff, Review) and outcome["reason"] == "required_fields":
                        try:
                            update = handoff.approved(page)
                        except Handoff as exc:
                            update = result("needs_user", str(exc))
                        except HirejutsuError:
                            update = result("needs_user", "form_changed")
                        if update:
                            outcome = update
                            publish(update)
            except WindowClosed:
                pass
