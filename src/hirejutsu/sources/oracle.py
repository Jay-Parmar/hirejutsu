"""Oracle Recruiting Cloud career sites, read through the API their own pages use."""

from dataclasses import replace

from ..companies import Company
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import DetailSource, remote_from

PAGE = 200  # jobs asked for at once
# Each company words the workplace type its own way, like Field for remote, but the codes are the same.
REMOTE = {"ORA_REMOTE": True, "ORA_HYBRID": False, "ORA_ON_SITE": False}
# The parts of a posting, with the headings the job page puts above them.
PARTS = {
    "ExternalDescriptionStr": "",
    "ExternalResponsibilitiesStr": "Responsibilities",
    "ExternalQualificationsStr": "Qualifications",
}


def host(board: Company) -> str:
    """Boards are named host/site, like jpmc.fa.oraclecloud.com/CX_1001, as every company has its own host."""
    return board.slug.partition("/")[0]


def site(board: Company) -> str:
    """The site of a board, the part of its careers page address after /sites/."""
    return board.slug.partition("/")[2]


def careers_page(board: Company) -> str:
    """The page that lists a board's open jobs."""
    return f"https://{host(board)}/hcmUI/CandidateExperience/en/sites/{site(board)}"


def locations(item: dict) -> str:
    """The job's main location and its other ones, then the towns of its offices that those leave out."""
    places = [item.get("PrimaryLocation"), *(place.get("Name") for place in item.get("secondaryLocations") or [])]
    names = [clean(place) for place in places if clean(place)]
    # Many jobs only name the country, like India, and the town is in the office address of the posting.
    # An office in another country is the employer's own address, not where the job is.
    for office in [*(item.get("workLocation") or []), *(item.get("otherWorkLocations") or [])]:
        town = clean(office.get("TownOrCity"))
        abroad = office.get("Country") != item.get("PrimaryLocationCountry")
        if town and not abroad and town.lower() not in "; ".join(names).lower():
            names.append(town)
    return "; ".join(names)


def remote(item: dict, location: str) -> bool | None:
    """From the job's workplace type, or else from a location like "Remote, United States"."""
    code = item.get("WorkplaceTypeCode")
    return REMOTE[code] if code in REMOTE else remote_from(location)


def description(info: dict) -> str:
    """The parts of a posting as one text, each under its heading."""
    lines: list[str] = []
    for field, heading in PARTS.items():
        text = html_to_text(info.get(field))
        # Some companies repeat the same text in every part.
        if text and text not in lines:
            lines += [heading, text] if heading else [text]
    return "\n".join(lines)


@register
class Oracle(DetailSource):
    """Lists newest jobs first, 200 at a time, and only gives descriptions per job. Reading stops at old
    jobs and after max_pages, so a job missing from a fetch may still be open and the source is not complete."""

    name = "oracle"
    label = "Oracle Recruiting Cloud career pages"
    defaults = {**DetailSource.defaults, "max_pages": 5}

    def find(self, board: Company, resource: str, finder: str, expand: str) -> list[dict]:
        """What a finder of the careers site's API gives."""
        params = {"onlyData": "true", "expand": expand, "finder": finder}
        url = f"https://{host(board)}/hcmRestApi/resources/latest/{resource}"
        return self.client.get_json(url, params).get("items") or []

    def search(self, board: Company, offset: int, limit: int = PAGE) -> dict:
        """A page of the board's jobs, newest first."""
        finder = f"findReqs;siteNumber={site(board)},limit={limit},offset={offset},sortBy=POSTING_DATES_DESC"
        found = self.find(board, "recruitingCEJobRequisitions", finder, "requisitionList.secondaryLocations")
        return found[0] if found else {}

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

    def job_details(self, board: Company, job: Job) -> Job:
        finder = f'ById;Id="{job.external_id.partition(":")[2]}",siteNumber={site(board)}'
        info = self.find(board, "recruitingCEJobRequisitionDetails", finder, "all")[0]
        location = locations(info) or job.location
        return replace(
            job,
            title=clean(info.get("Title")) or job.title,
            location=location,
            remote=remote(info, location),
            description=description(info),
            posted_at=parse_date(info.get("ExternalPostedStartDate")) or job.posted_at,
            employment_type=clean(info.get("JobSchedule")),
            department=clean(info.get("Category")),
        )

    def probe(self, board: Company) -> tuple[int, str]:
        # The job list gives no company name.
        return self.search(board, 0, limit=1).get("TotalJobsCount") or 0, ""

    def to_job(self, board: Company, item: dict) -> Job:
        location = locations(item)
        return Job(
            source=self.name,
            # Job ids are only unique within one company's site.
            external_id=f"{host(board)}:{item['Id']}",
            title=clean(item.get("Title")),
            company=board.name,
            url=f"{careers_page(board)}/job/{item['Id']}",
            location=location,
            remote=remote(item, location),
            posted_at=parse_date(item.get("PostedDate")),
        )
