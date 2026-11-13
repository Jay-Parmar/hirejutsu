"""Filling Greenhouse, Lever and Ashby application forms from the applicant details.

Each of them asks for the whole application on one page. Like workday.py, everything here works on a
small page object, so it runs the same against the browser (see browser.py) and against the fake page
in the tests.
"""

from urllib.parse import parse_qs, urlparse

from .companies import GREENHOUSE_HOSTS
from .workday import job_page

LEVER_HOSTS = ("jobs.lever.co", "jobs.eu.lever.co")
ASHBY_HOST = "jobs.ashbyhq.com"
WORKDAY_HOSTS = (".myworkdayjobs.com", ".myworkdaysite.com")
# Lever and Ashby show the form on a page of its own, after the job's link.
FORM_PAGES = {"lever": "/apply", "ashby": "/application"}


def posting(link: str) -> tuple[str, str] | None:
    """The form system a job link is on and the job's id there, like ("lever", id), or None for other sites."""
    url = urlparse(link if "://" in link else f"https://{link}")
    host = (url.hostname or "").lower()
    path = [part for part in url.path.split("/") if part]
    query = parse_qs(url.query)
    if host in GREENHOUSE_HOSTS:
        # Job pages are /{board}/jobs/{id}, and embedded forms /embed/job_app?token={id}.
        found = "greenhouse", query.get("token", [""])[0] if path[:1] == ["embed"] else after(path, "jobs")
    elif "gh_jid" in query:
        # A company's own careers page with a Greenhouse form in it.
        found = "greenhouse", query["gh_jid"][0]
    elif host in LEVER_HOSTS:
        found = "lever", path[1] if len(path) > 1 else ""
    elif host == ASHBY_HOST:
        found = "ashby", path[1] if len(path) > 1 else ""
    elif host.endswith(WORKDAY_HOSTS):
        found = "workday", job_page(link)
    else:
        return None
    return found if found[1] else None


def form_page(link: str, system: str) -> str:
    """The link of the page with the job's form. Greenhouse and Workday show it on the job's own page."""
    url = urlparse(link)
    end = FORM_PAGES.get(system, "")
    path = url.path.rstrip("/")
    if not end or path.endswith(end):
        return link
    return url._replace(path=path + end).geturl()


def after(path: list[str], name: str) -> str:
    """The path segment that follows name, as in /acme/jobs/{id}."""
    return path[path.index(name) + 1] if name in path[:-1] else ""
