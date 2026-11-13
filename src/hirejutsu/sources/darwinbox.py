"""Darwinbox career pages, read through the API their own pages use."""

from ..companies import Company
from ..models import Job
from ..text import clean, html_to_text, parse_date
from . import register
from .ats import AtsSource, pay_period, tags

PAGE = 100  # the most Darwinbox returns at once
REMOTE = {0: False, 1: True}


def host(board: Company) -> str:
    """Boards on darwinbox.in go by their subdomain, boards on other Darwinbox domains by their host."""
    name = board.slug.partition("/")[0]
    return name if "." in name else f"{name}.darwinbox.in"


def group_company(board: Company) -> str:
    """The company id of a board shared by a group of companies, written after a slash as in godigit/a651fd."""
    return board.slug.partition("/")[2]


def careers_page(board: Company) -> str:
    """The page that lists a board's open jobs."""
    return f"https://{host(board)}/ms/candidatev2/{group_company(board) or 'main'}/careers"


@register
class Darwinbox(AtsSource):
    name = "darwinbox"
    label = "Darwinbox career pages"
    complete = True

    def search(self, board: Company, page: int, limit: int = PAGE) -> dict:
        payload = {"page": page, "limit": limit}
        if group_company(board):
            payload["companyId"] = group_company(board)
        return self.client.post_json(f"https://{host(board)}/ms/candidateapi/job/alljobs", payload)

    def board_jobs(self, board: Company) -> list[Job]:
        jobs, page = [], 1
        while True:
            data = self.search(board, page)
            items = data.get("data") or []
            jobs += [self.to_job(board, item) for item in items]
            if not items or len(jobs) >= data.get("job_counts", 0):
                return jobs
            page += 1

    def probe(self, board: Company) -> tuple[int, str]:
        # The job list gives no company name.
        return self.search(board, 1, limit=1).get("job_counts") or 0, ""

    def to_job(self, board: Company, item: dict) -> Job:
        description = html_to_text(item.get("jd"))
        if item.get("experience"):
            # The years asked are a field of their own and often missing from the text.
            description = f"{description}\nExperience: {clean(item['experience'])}".strip()
        site = group_company(board) or "main"
        return Job(
            source=self.name,
            external_id=item["id"],
            title=clean(item.get("title") or item.get("designation_name")),
            company=board.name,
            url=f"https://{host(board)}/ms/candidatev2/{site}/careers/jobDetails/{item['id']}",
            location="; ".join(clean(place) for place in item.get("tool_tip_locations") or [] if clean(place)),
            remote=REMOTE.get(item.get("is_remote")),
            description=description,
            # posted_on is when the job went up on the careers page, created_on when it was opened inside.
            posted_at=parse_date(item.get("posted_on") or item.get("created_on")),
            salary_min=amount(item.get("salary_min")),
            salary_max=amount(item.get("salary_max")),
            salary_currency=item.get("salary_currency") or "",
            salary_period=pay_period(item.get("salary_timeframe")),
            employment_type=clean(item.get("emp_type_name")),
            department=clean(item.get("department_name_only")),
            tags=tags(item.get("functional_area_name")),
        )


def amount(value) -> float | None:
    return float(value) if value else None
