"""Filling Greenhouse, Lever and Ashby application forms from the applicant details.

Each of them asks for the whole application on one page. Like workday.py, everything here works on a
small page object, so it runs the same against the browser (see browser.py) and against the fake page
in the tests.
"""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .applicant import Applicant
from .companies import GREENHOUSE_HOSTS
from .forms import UPLOADS, Field, Report, Want, fill_values, find
from .workday import job_page

NAMES = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workday": "Workday"}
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


def fill_form(page, system: str, details: Applicant, resume: Path | None = None) -> Report:
    """Fill the empty fields hirejutsu knows on a Greenhouse, Lever or Ashby form."""
    report = Report(f"{NAMES[system]} form")
    # The resume goes first, as Lever reads it and fills in the fields that are still empty.
    upload = str(resume) if resume and resume.suffix.lower() in UPLOADS else ""
    fill_values(page, [Want(upload, ("resume", "_systemfield_resume"), r"resume|cv", kinds=("file",))], report)
    fill_values(page, contact(details, page.fields()), report)
    fill_values(page, current_job(details), report)
    fill_values(page, links(details.links), report)
    # A check box left empty is an answer too, unless the form needs it ticked.
    report.left = [item for item in page.fields() if not item.value and (item.required or item.kind != "checkbox")]
    return report


def contact(details: Applicant, fields: list[Field]) -> list[Want]:
    """Where your name, email, phone number and place go."""
    address = details.address
    country = address.get("country", "")
    # Greenhouse asks for the country of the phone number in a box of its own.
    split = bool(country) and find(fields, Want(country, ("country",))) is not None
    phone = f"{details.phone_code} {details.phone}" if details.phone and details.phone_code and not split else details.phone
    place = ", ".join(filter(None, (address.get("city"), address.get("state"), country)))
    return [
        Want(details.first_name, ("first_name",), r"(legal )?first name"),
        Want(details.last_name, ("last_name",), r"(legal )?last name"),
        # Lever and Ashby ask for the whole name in one box.
        Want(details.name, ("name", "_systemfield_name"), r"(full )?name$"),
        Want(details.email, ("email", "_systemfield_email"), r"e-?mail"),
        Want(country if split else "", ("country",)),
        Want(phone, ("phone",), r"phone|mobile"),
        Want(place, ("candidate-location", "location"), r"(current )?location( \(city\))?$"),
    ]


def current_job(details: Applicant) -> list[Want]:
    """Where the company and title of your current job go. It is the first job without an end date."""
    current = next((position for position in details.work if not position.end), None)
    if current is None:
        return []
    return [
        Want(current.company, ("org",), r"current (company|employer)( name)?$"),
        Want(current.title, (), r"current (job )?title$|current (role|position)$"),
    ]


def links(urls: dict) -> list[Want]:
    """Where LinkedIn, GitHub and your own site go. Your site is the portfolio link, or else any other one."""
    site = urls.get("portfolio") or next((url for name, url in urls.items() if name not in ("linkedin", "github")), "")
    return [
        Want(urls.get("linkedin", ""), ("urls[LinkedIn]",), r"linkedin"),
        Want(urls.get("github", ""), ("urls[GitHub]",), r"github"),
        Want(site, ("urls[Portfolio]",), r"(personal )?(website|portfolio)"),
    ]
