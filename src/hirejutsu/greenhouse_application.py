"""Fill a verified posting on a hosted Greenhouse board."""

from collections.abc import Callable
from pathlib import Path

from . import verified_application
from .applicant import Applicant
from .destinations import target_url

FORM_WAIT = 10


def target(link: str) -> str | None:
    return target_url(link, "greenhouse")


class GreenhousePage(verified_application.VerifiedPage):
    system = "greenhouse"
    identity_fields = {"first_name", "last_name", "email"}

    def matches(self, link: str) -> bool:
        return target(link) == self.expected_url


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Leave the hosted form open for review."""
    verified_application.run(settings, target(url), details, resume, letter, handoff, GreenhousePage, FORM_WAIT)
