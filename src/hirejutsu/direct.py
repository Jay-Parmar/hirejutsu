"""Pointing picks from job boards at the company's own careers page, where applications get read."""

from urllib.parse import quote

from .companies import Company, workday_url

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


def careers_page(company: Company) -> str:
    """The web address of a board's careers page."""
    if company.ats == "workday":
        return workday_url(company.slug)
    return CAREERS_PAGES[company.ats].format(quote(company.slug))
