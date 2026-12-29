"""Fill a hosted Ashby application for review."""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from . import verified_application
from .applicant import Applicant
from .fill import ASHBY_HOST

POSTING = re.compile(
    r"/([a-zA-Z0-9](?:[a-zA-Z0-9_.-]|%20)*)/"
    r"([a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})(?:/application)?/?"
)
FORM_WAIT = 10


def target(link: str) -> str | None:
    """Return the application URL for one Ashby board and posting."""
    if re.search(r"[\s\x00-\x1f\x7f\\]", link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    if url.scheme != "https" or url.netloc.lower() != ASHBY_HOST:
        return None
    found = POSTING.fullmatch(url.path)
    if found is None:
        return None
    return f"https://{ASHBY_HOST}/{found[1]}/{found[2]}/application"


class AshbyPage(verified_application.VerifiedPage):
    system = "ashby"
    identity_fields = {"_systemfield_name", "_systemfield_email"}
    resume_id = "_systemfield_resume"
    # The optional survey repeats the container inside the main application.
    form_selector = ".ashby-application-form-container:not(.ashby-application-form-container *)"

    def matches(self, link: str) -> bool:
        return target(link) == self.expected_url and urlsplit(link).path.rstrip("/").endswith("/application")

    def find_form(self, tab) -> list[dict]:
        rows = super().find_form(tab)
        # The reader lists the field path first. A nested input's name can belong to another field.
        for row in rows:
            row["ids"] = row["ids"][:1]
        return rows

    def verify_form(self, form) -> None:
        # Ashby's container has no native form owner. Reject mixed forms before uploading anything.
        safe = form.evaluate("""root => {
            if (root.closest('form') || root.querySelector('form, [form], [formaction]')) return false;
            if (document.querySelector('#application-form')) return false;
            const nested = root.querySelectorAll('.ashby-application-form-container');
            return [...nested].every(group => group.closest('.ashby-survey-form-container'));
        }""")
        if not safe:
            raise verified_application.Handoff("unexpected_form_action")

    def verify_control(self, element, kind: str) -> None:
        safe = element.evaluate("""(element, [selector, kind]) => {
            const roots = document.querySelectorAll(selector);
            const box = element.closest('[data-field-path][data-hirejutsu-field]');
            if (roots.length !== 1 || !box?.dataset.fieldPath || !roots[0].contains(box)) return false;
            const unsafe = 'form, [form], [formaction], a, .ashby-application-form-submit-button';
            if (element.form || element.closest(unsafe)) return false;
            if (kind === 'control') {
                return element.matches('input, select, textarea')
                    && !['submit', 'image', 'button', 'reset', 'hidden'].includes(element.type);
            }
            if (kind === 'option') return element.matches('div[role="option"], li[role="option"]');
            if (element.matches('button')) {
                // Yes and No can omit type, so their default DOM type is submit even without a form.
                return element.matches('.ashby-application-form-input-yesno-option[aria-pressed="false"]')
                    && element.closest('.ashby-application-form-input-yesno')
                    && (!element.hasAttribute('type') || element.type === 'button')
                    && /^(yes|no)$/i.test(element.textContent.trim());
            }
            const input = element.matches('label') ? element.control : element;
            return box.contains(input) && !input.form
                && input.matches('input[type="radio"], input[type="checkbox"]');
        }""", [self.form_selector, kind])
        if not safe:
            raise verified_application.Handoff("unexpected_form_action")


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Leave the application open for review."""
    verified_application.run(settings, target(url), details, resume, letter, handoff, AshbyPage, FORM_WAIT)
