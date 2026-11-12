"""Keka career pages, read through the API their own pages use."""

import re

from ..companies import Company
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import AtsSource, remote_from, tags

# The job list is asked for with the company's id, which only its careers page gives.
COMPANY_ID = re.compile(r"/ats/documents/([0-9a-f-]{36})/")
JOB_TYPES = {1: "Part time", 2: "Full time"}
# salaryPeriod 0 is "Not Available" and 2 is every two weeks.
PERIODS = {1: "hour", 3: "month", 4: "year"}


@register
class Keka(AtsSource):
    name = "keka"
    label = "Keka career pages"
    complete = True

    def board_jobs(self, board: Company) -> list[Job]:
        careers = f"https://{board.slug}.keka.com/careers/"
        found = COMPANY_ID.search(self.client.get_text(careers))
        if not found:
            # Unknown companies are sent to a "not found" page.
            raise ValueError(f"no job list on {careers}")
        items = self.client.get_json(f"{careers}api/embedjobs/default/active/{found[1]}")
        return [self.to_job(board, item) for item in items]

    def to_job(self, board: Company, item: dict) -> Job:
        places = item.get("jobLocations") or []
        names = [", ".join(part for part in (clean(place.get("city")), clean(place.get("countryName"))) if part)
                 for place in places]
        description = html_to_text(item.get("description"))
        experience = clean(item.get("experience"))
        if experience:
            # The years asked are a field of their own, like "3-5" or "5-6 Years".
            unit = "" if "year" in experience.lower() else " years"
            description = f"{description}\nExperience: {experience}{unit}".strip()
        job = Job(
            source=self.name,
            external_id=str(item["id"]),
            title=clean(item.get("title")),
            company=board.name,
            url=f"https://{board.slug}.keka.com/careers/jobdetails/{item['id']}",
            location="; ".join(name for name in names if name),
            remote=remote_from(" ".join(clean(place.get("name")) for place in places)),
            description=description,
            posted_at=parse_date(item.get("publishedOn")),
            employment_type=JOB_TYPES.get(item.get("jobType"), ""),
            department=clean(item.get("departmentName")),
            tags=tags(*(item.get("skillNames") or [])),
        )
        pay = item.get("salaryRange") or {}
        # Jobs without pay show a maximum of 0.
        if pay.get("maximum"):
            job.salary_min = pay.get("minimum") or None
            job.salary_max = pay["maximum"]
            job.salary_currency = pay.get("currency") or ""
            job.salary_period = PERIODS.get(pay.get("salaryPeriod"), "")
        return job
