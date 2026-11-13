"""Oracle Recruiting Cloud career sites, read through the API their own pages use."""

from ..companies import Company
from ..models import Job
from ..text import clean, parse_date
from . import register
from .ats import AtsSource, remote_from

PAGE = 200  # jobs asked for at once
# Each company words the workplace type its own way, like Field for remote, but the codes are the same.
REMOTE = {"ORA_REMOTE": True, "ORA_HYBRID": False, "ORA_ON_SITE": False}


def parts(board: Company) -> tuple[str, str]:
    """The host and the site of a board written as host/site, like jpmc.fa.oraclecloud.com/CX_1001."""
    host, _, site = board.slug.partition("/")
    return host, site


def careers_page(board: Company) -> str:
    """The page that lists a board's open jobs."""
    host, site = parts(board)
    return f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}"


def locations(item: dict) -> str:
    """The job's main location followed by its other ones."""
    places = [item.get("PrimaryLocation"), *(place.get("Name") for place in item.get("secondaryLocations") or [])]
    return "; ".join(clean(place) for place in places if clean(place))


def remote(item: dict, location: str) -> bool | None:
    """From the job's workplace type, or else from a location like "Remote, United States"."""
    code = item.get("WorkplaceTypeCode")
    return REMOTE[code] if code in REMOTE else remote_from(location)


@register
class Oracle(AtsSource):
    """Lists newest jobs first, 200 at a time. Reading stops at old jobs and after max_pages, so a job
    missing from a fetch may still be open and the source is not complete."""

    name = "oracle"
    label = "Oracle Recruiting Cloud career pages"
    defaults = {**AtsSource.defaults, "max_pages": 5}

    def search(self, board: Company, offset: int, limit: int = PAGE) -> dict:
        """A page of the board's jobs, newest first."""
        host, site = parts(board)
        finder = f"findReqs;siteNumber={site},limit={limit},offset={offset},sortBy=POSTING_DATES_DESC"
        params = {"onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder}
        data = self.client.get_json(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions", params)
        return (data.get("items") or [{}])[0]

    def board_jobs(self, board: Company) -> list[Job]:
        jobs = []
        for _ in range(self.settings["max_pages"]):
            found = self.search(board, len(jobs))
            listed = [self.to_job(board, item) for item in found.get("requisitionList") or []]
            jobs += listed
            old = all(job.posted_at and job.posted_at < self.since for job in listed)
            if old or len(jobs) >= (found.get("TotalJobsCount") or 0):
                break
        return jobs

    def to_job(self, board: Company, item: dict) -> Job:
        host, _ = parts(board)
        location = locations(item)
        return Job(
            source=self.name,
            # Job ids are only unique within one company's site.
            external_id=f"{host}:{item['Id']}",
            title=clean(item.get("Title")),
            company=board.name,
            url=f"{careers_page(board)}/job/{item['Id']}",
            location=location,
            remote=remote(item, location),
            posted_at=parse_date(item.get("PostedDate")),
        )
