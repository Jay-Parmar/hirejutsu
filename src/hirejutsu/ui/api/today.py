"""Today: the day's picks and what to do about them."""

from datetime import date, datetime

from ... import followups, referrals
from ...app import App
from ...models import Match
from ...report import age, salary, source_label, web_link, where
from ..routes import Request, route

# More days than any application waits, so make_todo notes no reply on none.
NEVER = 100_000


@route("GET", "/api/today")
def today(request: Request) -> dict:
    """The day's picks, numbered as the report and the -t option of the commands number them."""
    now = datetime.now().astimezone()
    picks = request.app.store.picks(now.date())
    return {
        "day": now.date().isoformat(),
        "date": f"{now:%A}, {now.day} {now:%B}",
        "picks": [pick(number, match, now.date()) for number, match in enumerate(picks, start=1)],
        "todo": todo(request.app, picks, now),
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
    # make_todo also notes no reply on applications that waited too long, but showing a screen must change
    # nothing. hirejutsu run and followups note them.
    settings = {**app.config.section("followups", followups.FOLLOWUPS_DEFAULTS), "no_reply_days": NEVER}
    network = referrals.load_network(app.config, strict=False)
    return followups.make_todo(app.store, picks, network, settings, now)
