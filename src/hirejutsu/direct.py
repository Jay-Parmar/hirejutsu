"""Pointing picks from job boards at the company's own careers page, where applications get read."""

import logging
from datetime import datetime
from html import escape
from urllib.parse import quote

from .companies import (
    ATSES, URL_IN_TEXT, Company, detect, find_boards, load_companies, read_user, same_company, save_companies,
    workday_url,
)
from .config import Config
from .destinations import posting_for
from .errors import HirejutsuError
from .models import Job, Match, Profile
from .ranking import rank
from .sources import darwinbox, oracle

log = logging.getLogger(__name__)

DIRECT_DEFAULTS = {"add_companies": True}
# Sites that list other companies' jobs. Hacker News is not one, as companies post their own jobs there.
JOB_BOARDS = (
    "linkedin", "indeed", "naukri", "glassdoor", "ziprecruiter",
    "remoteok", "remotive", "weworkremotely", "himalayas", "jobicy", "workingnomads", "fourdayweek", "arbeitnow",
)
# Where each ATS lists a company's open jobs, by board name. Workday, Darwinbox and Oracle boards have their own.
CAREERS_PAGES = {
    "greenhouse": "https://job-boards.greenhouse.io/{}",
    "lever": "https://jobs.lever.co/{}",
    "ashby": "https://jobs.ashbyhq.com/{}",
    "smartrecruiters": "https://jobs.smartrecruiters.com/{}",
    "recruitee": "https://{}.recruitee.com",
    "workable": "https://apply.workable.com/{}",
    "personio": "https://{}.jobs.personio.de",
    "breezy": "https://{}.breezy.hr",
    "bamboohr": "https://{}.bamboohr.com/careers",
    "teamtailor": "https://{}.teamtailor.com/jobs",
    "keka": "https://{}.keka.com/careers",
    "zohorecruit": "https://{}/jobs/Careers",
}


def prefer_hosted(jobs: list[Job], seen: set[str]) -> list[Job]:
    """Rank the employer's version so the score and reasons describe the chosen posting."""
    chosen = {}
    for job in jobs:
        target = posting_for(job.url)
        key = target[1] if target else job.key
        if job.key in seen or key in seen:
            continue
        if key not in chosen or (target and job.source == target[0]):
            chosen[key] = job
    return list(chosen.values())


def point(matches: list[Match], jobs: list[Job], profile: Profile, settings: dict, now: datetime,
          config: Config) -> list[Match]:
    """The picks, with those from job boards swapped for their career page copy or led by the careers page."""
    copies = career_copies(matches, jobs, profile, settings, now)
    try:
        companies = load_companies(config)
    except HirejutsuError as exc:
        # The daily picks must not fail over a mistake in companies.yaml.
        log.warning("Linking careers pages without the companies list: %s", exc)
        companies = []
    return [_pointed(match, copies, companies) for match in matches]


def _pointed(match: Match, copies: dict[str, Job], companies: list[Company]) -> Match:
    job = match.job
    if job.source not in JOB_BOARDS:
        return match
    copy = copies.get(job.posting_key)
    if copy and copy.fingerprint == job.fingerprint and copy.location == job.location and copy.remote == job.remote:
        return Match(copy, match.score, match.reasons)
    board = careers_board(job, companies)
    if not board:
        return match
    return Match(job, match.score, [careers_reason(job, board), *match.reasons])


def careers_reason(job: Job, board: Company) -> str:
    """Like "Apply on Acme's careers page: https://jobs.lever.co/acme"."""
    return f"Apply on {job.company or 'the company'}'s careers page: {careers_page(board)}"


def add_companies(config: Config, matches: list[Match]) -> list[tuple[Company, Job]]:
    """Add the boards that job board picks name to companies.yaml, and return each with the job that named it."""
    if not config.section("direct", DIRECT_DEFAULTS)["add_companies"]:
        return []
    try:
        companies = load_companies(config)
        known = {company.key for company in companies} | set(read_user(config.home)[1])
    except HirejutsuError:
        # A broken companies.yaml is left as it is. Picking the jobs warned about it already.
        return []
    added: dict[str, tuple[Company, Job]] = {}
    for match in matches:
        job = match.job
        board = careers_board(job, companies) if job.source in JOB_BOARDS else None
        if board and board.key not in known:
            added.setdefault(board.key, (Company(board.ats, board.slug, job.company or board.slug), job))
    if added:
        save_companies(config.home, [company for company, _ in added.values()])
    return list(added.values())


def career_copies(matches: list[Match], jobs: list[Job], profile: Profile, settings: dict,
                  now: datetime) -> dict[str, Job]:
    """Only a verified posting on the same employer board can replace a pick."""
    wanted = {match.job.posting_key for match in matches if match.job.source in JOB_BOARDS}
    copies = [job for job in jobs if job.source in ATSES and job.posting_key in wanted]
    if not copies:
        return {}
    # Ranked only to apply your filters, so a posting of the same title in a city you can't work in is
    # left out. min_score is not applied, as scores depend on the other jobs ranked.
    size = len(copies)
    ranked = rank(copies, profile, {**settings, "top": size, "per_company": size, "min_score": 0}, now)
    return {match.job.posting_key: match.job for match in ranked}


def careers_board(job: Job, companies: list[Company]) -> Company | None:
    """The board of the job's company in the companies list, or else the one the job names."""
    return listed_board(job, companies) or named_board(job)


def listed_board(job: Job, companies: list[Company]) -> Company | None:
    """The board of the job's company in the companies list, ignoring case and endings like Inc."""
    return next((company for company in companies if same_company(job.company, company.name)), None)


def named_board(job: Job) -> Company | None:
    """The board the job's link is on, or else the only one its description links to."""
    found = detect(job.url)
    boards = {found} if found else find_boards(job.description)
    return Company(*boards.pop()) if len(boards) == 1 else None


def careers_page(company: Company) -> str:
    """The web address of a board's careers page."""
    if company.ats == "workday":
        return workday_url(company.slug)
    if company.ats == "darwinbox":
        return darwinbox.careers_page(company)
    if company.ats == "oracle":
        return oracle.careers_page(company)
    return CAREERS_PAGES[company.ats].format(quote(company.slug))


def reason_html(reason: str) -> str:
    """A reason escaped for HTML, with the web addresses in it as links."""
    html, end = "", 0
    for found in URL_IN_TEXT.finditer(reason):
        # A full stop or comma right after an address ends the sentence, not the address.
        url = found[0].rstrip(".,;:!?")
        html += escape(reason[end:found.start()]) + _link_html(url)
        end = found.start() + len(url)
    return html + escape(reason[end:])


def _link_html(url: str) -> str:
    link = escape(url)
    # A long address may break anywhere, so the page does not scroll sideways on a phone.
    return f'<a href="{link}" target="_blank" rel="noopener noreferrer" style="overflow-wrap: anywhere">{link}</a>'
