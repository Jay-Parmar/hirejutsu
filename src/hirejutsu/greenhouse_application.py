"""Fill a verified posting on a hosted Greenhouse board."""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from . import verified_application
from .applicant import Applicant
from .companies import GREENHOUSE_HOSTS

POSTING = re.compile(r"/[a-zA-Z0-9][a-zA-Z0-9_-]*/jobs/[0-9]+/?")
FORM_WAIT = 10


def target(link: str) -> str | None:
    """Normalize the board hostname without changing region, board or job ID."""
    if re.search(r"[\s\x00-\x1f\x7f\\]", link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    host = url.netloc.lower()
    if url.scheme != "https" or host not in GREENHOUSE_HOSTS or not POSTING.fullmatch(url.path):
        return None
    if host.startswith("boards."):
        host = "job-" + host
    return f"https://{host}{url.path.rstrip('/')}"


class GreenhousePage(verified_application.VerifiedPage):
    system = "greenhouse"
    identity_fields = {"first_name", "last_name", "email"}

    def matches(self, link: str) -> bool:
        return target(link) == self.expected_url


def run(settings: dict, url: str, details: Applicant, resume: Path, letter: Path | None,
        handoff: Callable[[dict], None]) -> None:
    """Leave the hosted form open for review."""
    verified_application.run(settings, target(url), details, resume, letter, handoff, GreenhousePage, FORM_WAIT)
