"""Canonical application pages for individual hosted postings."""

import re
from urllib.parse import urlsplit

GREENHOUSE_HOSTS = {
    "boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io",
}
LEVER_HOSTS = ("jobs.lever.co", "jobs.eu.lever.co")
ASHBY_HOST = "jobs.ashbyhq.com"

GREENHOUSE = re.compile(r"/[a-zA-Z0-9][a-zA-Z0-9_-]*/jobs/[0-9]+/?")
LEVER = re.compile(r"/([a-zA-Z0-9][a-zA-Z0-9_-]*)/([a-zA-Z0-9][a-zA-Z0-9_-]*)(?:/apply)?/?")
ASHBY = re.compile(
    r"/([a-zA-Z0-9](?:[a-zA-Z0-9_.-]|%20)*)/"
    r"([a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})(?:/application)?/?"
)


def target_for(link: str) -> tuple[str, str] | None:
    """The exact application page, preserving the region, board and posting ID."""
    if re.search(r"[\s\x00-\x1f\x7f\\]", link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    if url.scheme != "https":
        return None
    host = url.netloc.lower()
    if host in GREENHOUSE_HOSTS and GREENHOUSE.fullmatch(url.path):
        if host.startswith("boards."):
            host = "job-" + host
        return "greenhouse", f"https://{host}{url.path.rstrip('/')}"
    if host in LEVER_HOSTS and (found := LEVER.fullmatch(url.path)):
        return "lever", f"https://{host}/{found[1]}/{found[2]}/apply"
    if host == ASHBY_HOST and (found := ASHBY.fullmatch(url.path)):
        return "ashby", f"https://{host}/{found[1]}/{found[2]}/application"
    return None


def target_url(link: str, portal: str) -> str | None:
    target = target_for(link)
    return target[1] if target and target[0] == portal else None
