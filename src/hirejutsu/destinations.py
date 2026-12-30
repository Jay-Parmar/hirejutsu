"""Canonical application pages for individual hosted postings."""

import re
from urllib.parse import SplitResult, parse_qs, urlsplit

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
LINKEDIN_HOST = re.compile(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com")
LINKEDIN_JOB = re.compile(r"/jobs/view/(?:[^/]+-)?([0-9]+)/?")


def _public_link(link: str) -> SplitResult | None:
    if re.search(r"[\s\x00-\x1f\x7f\\]", link):
        return None
    try:
        url = urlsplit(link)
    except ValueError:
        return None
    if url.scheme in ("https", "http") and url.netloc.lower() == url.hostname:
        return url
    return None


def target_for(link: str) -> tuple[str, str] | None:
    """The exact application page, preserving the region, board and posting ID."""
    url = _public_link(link)
    return _target(url) if url else None


def _target(url: SplitResult) -> tuple[str, str] | None:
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


def posting_for(link: str) -> tuple[str, str] | None:
    """Match a posting for history and ranking without making it a supported fill target."""
    url = _public_link(link)
    if not url:
        return None
    if target := _target(url):
        return target
    host = url.hostname
    if host.endswith((".myworkdayjobs.com", ".myworkdaysite.com")):
        from .workday import job_identity

        if key := job_identity(link):
            return "workday", f"https://{key}"
    if LINKEDIN_HOST.fullmatch(host):
        if job := LINKEDIN_JOB.fullmatch(url.path):
            return "linkedin", f"https://www.linkedin.com/jobs/view/{job[1]}"
        if url.path.rstrip("/") == "/jobs/search" or url.path.startswith("/jobs/collections/"):
            ids = parse_qs(url.query, keep_blank_values=True).get("currentJobId", [])
            if len(ids) == 1 and re.fullmatch("[0-9]+", ids[0]):
                return "linkedin", f"https://www.linkedin.com/jobs/view/{ids[0]}"
    # Other sites may keep the only posting ID in a query or fragment.
    if "." in host and (url.path.strip("/") or url.query or url.fragment):
        return "", link
    return None


def source_posting(link: str, source: str) -> str | None:
    """Only a posting from its own provider can prove a source ID was reused."""
    posting = posting_for(link)
    return posting[1] if posting and posting[0] == source else None


def target_url(link: str, portal: str) -> str | None:
    target = target_for(link)
    return target[1] if target and target[0] == portal else None
