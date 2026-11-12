"""Pointing picks from job boards at the company's own careers page, where applications get read."""

from datetime import datetime
from urllib.parse import quote

from .companies import ATSES, Company, workday_url
from .models import Job, Match, Profile
from .ranking import rank

# Sites that list other companies' jobs. Hacker News is not one, as companies post their own jobs there.
JOB_BOARDS = (
    "linkedin", "indeed", "naukri", "glassdoor", "ziprecruiter",
    "remoteok", "remotive", "weworkremotely", "himalayas", "jobicy", "workingnomads", "fourdayweek", "arbeitnow",
)
# Where each ATS lists a company's open jobs, by board name. Workday boards have workday_url.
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
}


def point(matches: list[Match], jobs: list[Job], profile: Profile, settings: dict, now: datetime) -> list[Match]:
    """The picks, with those from job boards swapped for their copy on the company's career page."""
    copies = career_copies(matches, jobs, profile, settings, now)
    return [_pointed(match, copies) for match in matches]


def _pointed(match: Match, copies: dict[str, Job]) -> Match:
    job = match.job
    if job.source not in JOB_BOARDS:
        return match
    if job.fingerprint in copies:
        # The copy keeps the score and reasons that got the job picked.
        return Match(copies[job.fingerprint], match.score, match.reasons)
    return match


def career_copies(matches: list[Match], jobs: list[Job], profile: Profile, settings: dict,
                  now: datetime) -> dict[str, Job]:
    """The career page copy of each job board pick among the jobs, by fingerprint, when it passes your filters."""
    wanted = {match.job.fingerprint for match in matches if match.job.source in JOB_BOARDS}
    copies = [job for job in jobs if job.source in ATSES and job.fingerprint in wanted]
    # Ranked only to apply your filters, so a posting of the same title in a city you can't work in is
    # left out. min_score is not applied, as scores depend on the other jobs ranked.
    size = len(copies)
    ranked = rank(copies, profile, {**settings, "top": size, "per_company": size, "min_score": 0}, now)
    return {match.job.fingerprint: match.job for match in ranked}


def careers_page(company: Company) -> str:
    """The web address of a board's careers page."""
    if company.ats == "workday":
        return workday_url(company.slug)
    return CAREERS_PAGES[company.ats].format(quote(company.slug))
