"""Today: the day's picks and what to do about them."""

from datetime import date, datetime

from ...models import Match
from ...report import age, salary, source_label, web_link, where
from ..routes import Request, route


@route("GET", "/api/today")
def today(request: Request) -> dict:
    """The day's picks, numbered as the report and the -t option of the commands number them."""
    day = datetime.now().astimezone().date()
    picks = request.app.store.picks(day)
    return {
        "day": day.isoformat(),
        "date": f"{day:%A}, {day.day} {day:%B}",
        "picks": [pick(number, match, day) for number, match in enumerate(picks, start=1)],
    }


def pick(number: int, match: Match, day: date) -> dict:
    """One pick as the Today screen shows it."""
    job = match.job
    return {
        "number": number,
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "place": where(match),
        "remote": bool(job.remote),
        "salary": salary(job),
        "posted": age(job, day),
        "source": source_label(job.source),
        "score": match.score,
        "status": job.status,
        "url": web_link(job.url),
        "reasons": match.reasons,
    }
