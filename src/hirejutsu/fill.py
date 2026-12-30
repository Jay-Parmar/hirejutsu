"""Filling Greenhouse, Lever and Ashby application forms from the applicant details.

Each of them asks for the whole application on one page. Like workday.py, everything here works on a
small page object, so it runs the same against the browser (see browser.py) and against the fake page
in the tests.
"""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .answers import fill_questions
from .applicant import Applicant
from .companies import GREENHOUSE_HOSTS, companies_for, segment_after
from .config import Config
from .destinations import ASHBY_HOST, LEVER_HOSTS, board_host
from .errors import HirejutsuError
from .forms import PAUSE, UPLOADS, Field, Report, Want, fill_values, find, settle
from .models import Job
from .tailor import FOLDER, binding_path, document_revision, file_digest
from .workday import job_page

NAMES = {
    "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workday": "Workday",
    "smartrecruiters": "SmartRecruiters", "workable": "Workable", "recruitee": "Recruitee",
}
WORKDAY_HOSTS = (".myworkdayjobs.com", ".myworkdaysite.com")
# Lever and Ashby show the form on a page of its own, after the job's link.
FORM_PAGES = {"lever": "/apply", "ashby": "/application"}
# The ids of the box for your resume on Greenhouse and Lever, and on Ashby.
RESUME = ("resume", "_systemfield_resume")
# The id of the box on Greenhouse for the country of your phone number.
PHONE_COUNTRY = ("country",)
# A box that asks for a cover letter. Forms without one take it in the box for anything else to add.
COVER_LETTER = r".*cover letter"
ANYTHING_ELSE = r"additional information$"
# Voluntary self-identification: the ids Greenhouse, Lever and Ashby give each question, and how its label starts.
SELF_ID = {
    "gender": (("gender", "eeo[gender]", "_systemfield_eeoc_gender"), r"gender$"),
    "ethnicity": (("race", "eeo[race]", "_systemfield_eeoc_race"), r"race|ethnicity"),
    "veteran_status": (("veteran_status", "eeo[veteran]", "_systemfield_eeoc_veteran_status"), r"veteran"),
    "disability": (("disability_status", "eeo[disability]", "_systemfield_eeoc_disability_status"), r"disability"),
}
# Fields that take one of a few answers.
CHOICES = ("select", "radio", "checkboxes")


def posting(link: str) -> tuple[str, str] | None:
    """The form system a job link is on and the job's id there, like ("lever", id), or None for other sites."""
    url = urlparse(link if "://" in link else f"https://{link}")
    host = (url.hostname or "").lower()
    path = [part for part in url.path.split("/") if part]
    query = parse_qs(url.query)
    if host.endswith(WORKDAY_HOSTS):
        found = "workday", job_page(link)
    elif host in GREENHOUSE_HOSTS:
        # Job pages are /{board}/jobs/{id}, and embedded forms /embed/job_app?token={id}.
        found = "greenhouse", query.get("token", [""])[0] if path[:1] == ["embed"] else segment_after(path, "jobs")
    elif "gh_jid" in query and not board_host(host):
        # A company's own careers page with a Greenhouse form in it.
        found = "greenhouse", query["gh_jid"][0]
    elif host in LEVER_HOSTS:
        found = "lever", path[1] if len(path) > 1 else ""
    elif host == ASHBY_HOST:
        found = "ashby", path[1] if len(path) > 1 else ""
    else:
        return None
    return found if found[1] else None


def assisted(link: str, found: tuple[str, str]) -> bool:
    """Only Workday and embedded Greenhouse forms use the assisted workflow."""
    url = urlparse(link)
    if url.scheme != "https" or url.netloc.lower() != url.hostname or re.search(r"[\s\\]", link):
        return False
    if found[0] == "workday":
        return url.hostname.endswith(WORKDAY_HOSTS)
    if found[0] != "greenhouse" or not found[1].isdigit():
        return False
    query = parse_qs(url.query)
    if url.hostname in GREENHOUSE_HOSTS:
        return url.path.rstrip("/") == "/embed/job_app" and query.get("token") == [found[1]]
    if url.hostname in (*LEVER_HOSTS, ASHBY_HOST) or url.hostname.endswith(WORKDAY_HOSTS) or board_host(url.hostname):
        return False
    return query.get("gh_jid") == [found[1]]


def form_page(link: str, system: str) -> str:
    """The link of the page with the job's form. Greenhouse and Workday show it on the job's own page."""
    url = urlparse(link)
    end = FORM_PAGES.get(system, "")
    path = url.path.rstrip("/")
    if not end or path.endswith(end):
        return link
    return url._replace(path=path + end).geturl()


def saved_link(config: Config, job: Job) -> str:
    """The link to open for a saved job: its own, or for a Greenhouse job its page on the company's board.

    Greenhouse jobs often link to the company's own site, which may show the form in its own way. The board
    is known when the company is among yours.
    """
    if job.source != "greenhouse" or not job.external_id.isdigit() or not job.company:
        return job.url
    url = urlparse(job.url)
    if url.hostname in GREENHOUSE_HOSTS or url.scheme != "https" or url.hostname != url.netloc.lower():
        return job.url
    if url.hostname in (*LEVER_HOSTS, ASHBY_HOST) or url.hostname.endswith(WORKDAY_HOSTS) or board_host(url.hostname):
        return job.url
    named = parse_qs(url.query, keep_blank_values=True).get("gh_jid")
    last = url.path.rstrip("/").rsplit("/", 1)[-1]
    if (named and named != [job.external_id]) or (last.isdigit() and last != job.external_id):
        return job.url
    if not named and last != job.external_id:
        return job.url
    boards = {company.slug for company in companies_for(config, "greenhouse") if company.name == job.company}
    if len(boards) != 1:
        return job.url
    return f"https://job-boards.greenhouse.io/{boards.pop()}/jobs/{job.external_id}"


class OutdatedDocuments(HirejutsuError):
    """Saved documents need to be tailored again."""


def tailored_for(config: Config, job: Job, applicant: Applicant) -> tuple[Path | None, Path | None]:
    """The documents tailored for this saved posting, if its binding and files still match."""
    if job.id is None:
        return None, None
    try:
        binding = json.loads(binding_path(config, job.id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(binding, dict) or (binding.get("key"), binding.get("url")) != (job.key, job.url):
        return None, None
    folder = config.home / FOLDER
    resume = bound_file(folder, binding.get("resume"))
    if not resume:
        return None, None
    note = bound_file(folder, binding.get("note"))
    if (binding.get("revision") != document_revision(job, applicant)
            or binding.get("resume_hash") != file_digest(resume)
            or (note and binding.get("note_hash") != file_digest(note))):
        raise OutdatedDocuments(f"Tailor the documents for job {job.id} again to match the current posting and details.")
    return resume, note


def bound_file(folder: Path, name: object) -> Path | None:
    if not isinstance(name, str) or Path(name).name != name:
        return None
    path = folder / name
    return path if path.suffix.lower() == ".docx" and not path.is_symlink() and path.is_file() else None


def wait_for_form(page) -> None:
    """Wait until the page shows a form and its fields stop changing. Raises WindowClosed when the window is closed."""
    while not page.fields():
        page.wait(PAUSE)
    settle(page)


def fill_form(
    page, system: str, details: Applicant, resume: Path | None = None, cover_letter: Path | None = None,
    cover_text: str = "",
) -> Report:
    """Fill the empty fields hirejutsu knows on a Greenhouse, Lever or Ashby form.

    cover_text is the cover letter as text, for a form that asks for it in a box for text.
    """
    report = Report(f"{NAMES[system]} form")
    # The files go first, as Lever reads the resume and fills in the fields that are still empty.
    fill_values(page, [Want(readable(resume), RESUME, r"resume|cv", kinds=("file",))], report)
    fill_cover_letter(page, readable(cover_letter), cover_text, report)
    fill_values(page, contact(details), report)
    fill_values(page, phone_and_place(details, page.fields()), report)
    fill_values(page, current_job(details), report)
    fill_values(page, links(details.links), report)
    fill_questions(page, details, report)
    fill_values(page, self_id(details.answers), report)
    # A check box left empty is an answer too, unless the form needs it ticked.
    report.left = [item for item in page.fields() if not item.value and (item.required or item.kind != "checkbox")]
    return report


def readable(path: Path | None) -> str:
    """The path of a file to upload, or "" when there is none or it is of a kind forms cannot read."""
    return str(path) if path and path.suffix.lower() in UPLOADS else ""


def fill_cover_letter(page, upload: str, text: str, report: Report) -> None:
    """The cover letter goes in a box for files that asks for one, or else its text in a box for text."""
    box = Want(upload, ("cover_letter",), COVER_LETTER, kinds=("file",))
    if not find(page.fields(), box):
        box = Want(text, ("comments",), f"{COVER_LETTER}|{ANYTHING_ELSE}", kinds=("text", "textarea"))
    fill_values(page, [box], report)


def contact(details: Applicant) -> list[Want]:
    """Where your name and email go, and the country of your phone number."""
    return [
        Want(details.first_name, ("first_name",), r"(legal )?first name"),
        Want(details.last_name, ("last_name",), r"(legal )?last name"),
        # Lever and Ashby ask for the whole name in one box.
        Want(details.name, ("name", "_systemfield_name"), r"(full )?name$"),
        Want(details.email, ("email", "_systemfield_email"), r"e-?mail"),
        # Greenhouse asks for the country of the phone number in a box of its own.
        Want(details.address.get("country", ""), PHONE_COUNTRY),
    ]


def phone_and_place(details: Applicant, fields: list[Field]) -> list[Want]:
    """Where your phone number and your place go, once the country of the number is filled in."""
    address = details.address
    country = find(fields, Want("", PHONE_COUNTRY))
    phone = details.phone
    # The country code goes before the number, unless the form holds its country in a box of its own.
    if phone and details.phone_code and not (country and country.value):
        phone = f"{details.phone_code} {phone}"
    place = ", ".join(filter(None, (address.get("city"), address.get("state"), address.get("country"))))
    return [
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


def self_id(answers: dict) -> list[Want]:
    """Where your answers to the voluntary self-identification go. Questions you left empty are left for you."""
    return [Want(answers.get(key, ""), ids, label, kinds=CHOICES) for key, (ids, label) in SELF_ID.items()]
