"""Fill a verified Lever application and hand the live form back for review."""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from . import verified_application
from .applicant import Applicant
from .fill import LEVER_HOSTS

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


class LeverPage(verified_application.VerifiedPage):
    system = "lever"
    identity_fields = {"name", "email"}

    def matches(self, link: str) -> bool:
        return at_application(link, self.expected_url)


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Run the Lever playbook once and report its result before waiting for review."""
    verified_application.run(settings, target(url), details, resume, letter, handoff, LeverPage, FORM_WAIT)
