"""Greenhouse job boards."""

from ..companies import Company
from ..models import Job
from ..salary import salary_bounds, salary_period
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import DetailSource, listing_revision, remote_from, tags

API = "https://boards-api.greenhouse.io/v1/boards"


def pay_fields(ranges: list[dict]) -> dict:
    """A regional range can only cap the offer if every region has a comparable cap."""
    if not ranges or not all(isinstance(pay, dict) for pay in ranges):
        return {}
    units = {(str(pay.get("currency_type") or "").strip().upper(), salary_period(str(pay.get("title") or "")))
             for pay in ranges}
    if len(units) != 1:
        return {}
    currency, period = units.pop()
    bounds = [salary_bounds(pay.get("min_cents"), pay.get("max_cents")) for pay in ranges]
    lows, highs = zip(*bounds)
    return {
        "salary_min": min(lows) / 100 if all(lows) else None,
        "salary_max": max(highs) / 100 if all(highs) else None,
        "salary_currency": currency,
        "salary_period": period,
    }


@register
class Greenhouse(DetailSource):
    """The board list has no descriptions, so each wanted job is read on its own."""

    name = "greenhouse"
    label = "Greenhouse career pages"
    complete = True

    def board_jobs(self, board: Company) -> list[Job]:
        data = self.client.get_json(f"{API}/{board.slug}/jobs")
        jobs = []
        for item in data["jobs"]:
            job = self.to_job(board, item)
            job.detail_revision = listing_revision(job, item.get("updated_at") or "")
            jobs.append(job)
        return jobs

    def job_details(self, board: Company, job: Job) -> Job:
        item = self.client.get_json(f"{API}/{board.slug}/jobs/{job.external_id}", params={"pay_transparency": "true"})
        detail = self.to_job(board, item)
        detail.posted_at = detail.posted_at or job.posted_at
        return detail

    def to_job(self, board: Company, item: dict) -> Job:
        location = clean((item.get("location") or {}).get("name"))
        fields = {clean(field.get("name")).lower(): field.get("value") for field in item.get("metadata") or []}
        departments = [clean(department.get("name")) for department in item.get("departments") or []]
        offices = [clean(office.get("name")) for office in item.get("offices") or []]
        return Job(
            source=self.name,
            external_id=str(item["id"]),
            title=clean(item.get("title")),
            company=board.name or clean(item.get("company_name")),
            url=item.get("absolute_url") or f"https://job-boards.greenhouse.io/{board.slug}/jobs/{item['id']}",
            location=location,
            remote=remote_from(str(fields.get("workplace type") or location)),
            description=html_to_text(item.get("content")),
            posted_at=parse_date(item.get("first_published")),
            employment_type=clean(str(fields.get("employment type") or "")),
            department=departments[0] if departments else "",
            tags=tags(*departments, *offices),
            **pay_fields(item.get("pay_input_ranges") or []),
        )
