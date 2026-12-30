"""Today: the day's picks and what to do about them."""

from datetime import date, datetime

from ... import followups, referrals
from ...app import App
from ...models import Match
from ...report import age, salary, source_label, web_link, where
from ..routes import Request, route
from .applications import STAGES, queue_index
from .goals import progress


@route("GET", "/api/today")
def today(request: Request) -> dict:
    """The day's picks, numbered as the report and the -t option of the commands number them."""
    now = datetime.now().astimezone()
    day = now.date()
    picks = request.app.store.picks(day)
    queue = queue_index(request.app, day)
    stages = {item["id"]: item["stage"] for item in queue}
    counts = dict.fromkeys(STAGES, 0)
    for item in queue:
        counts[item["group"]] += 1
    earlier = len(stages.keys() - {match.job.id for match in picks})
    return {
        "day": day.isoformat(),
        "date": f"{now:%A}, {now.day} {now:%B}",
        "goals": progress(request.app, picks, now, active_only=True),
        "picks": [pick(number, match, day, stages.get(match.job.id)) for number, match in enumerate(picks, start=1)],
        "queue": {
            "counts": {"all": len(queue), **counts},
            "earlier": earlier,
            "preview": [] if picks else [
                {key: item[key] for key in ("id", "title", "company", "stage")} for item in queue[:3]
            ],
        },
        "todo": todo(request.app, picks, now),
    }


def pick(number: int, match: Match, day: date, stage: str | None = None) -> dict:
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
        "stage": stage,
        "closed": job.closed_at is not None,
        "url": web_link(job.url),
        "reasons": match.reasons if job.closed_at is None else [],
    }


def todo(app: App, picks: list[Match], now: datetime) -> list[str]:
    """What to apply to, who to ask and what to follow up on today, as the daily report says it."""
    # Today links to the full list on the Follow-ups screen instead.
    return followups.today_lines(todo_list(app, picks, now), more="")


def todo_list(app: App, picks: list[Match], now: datetime) -> followups.Todo:
    """The day's to-do list, as hirejutsu followups makes it, without changing anything."""
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    network = referrals.load_network(app.config, strict=False)
    return followups.make_todo(app.store, picks, network, settings, now, preview=True)
