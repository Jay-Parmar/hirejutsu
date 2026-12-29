"""Fill a verified Lever application and hand the live form back for review."""

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from . import verified_application
from .applicant import Applicant
from .destinations import target_url

FORM_WAIT = 10


def target(link: str) -> str | None:
    return target_url(link, "lever")


def at_application(link: str, expected: str) -> bool:
    """True only on the actual apply page for the selected posting."""
    return target(link) == expected and urlsplit(link).path.rstrip("/").endswith("/apply")


class LeverPage(verified_application.VerifiedPage):
    system = "lever"
    identity_fields = {"name", "email"}

    def matches(self, link: str) -> bool:
        return at_application(link, self.expected_url)


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Run the Lever playbook once and report its result before waiting for review."""
    verified_application.run(settings, target(url), details, resume, letter, handoff, LeverPage, FORM_WAIT)
