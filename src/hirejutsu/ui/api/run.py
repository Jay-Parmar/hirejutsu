"""Run: what hirejutsu run and watch do, started from the app and done in the background."""

from datetime import datetime

from ...app import App
from ...commands.fetch import FETCH_DEFAULTS
from ...commands.followups import today_part
from ...daily import pick_today
from ...followups import count
from ...pipeline import FetchResult, fetch_all
from ...report import report_settings, write_reports
from ...resume import load_profile
from ...sources import load_sources
from ..routes import Request, route
from ..tasks import Task
from .today import pick


@route("POST", "/api/run")
def run_now(request: Request) -> dict:
    """Start what hirejutsu run does: fetch every source that is on, pick today's best and write the reports."""
    return {"task": request.server.tasks.start("Run now", run).view()}


def run(app: App, task: Task) -> dict:
    """hirejutsu run, with a line for each step and what it came to as data."""
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    # Like run, a mistake in the report formats stops it before anything is fetched.
    report_settings(app.config)
    fetch(app, task, load_sources(app.config, app.client))
    task.say("Picking today's best")
    added = pick_today(app.store, app.config, profile, now)
    matches = app.store.picks(now.date())
    if not matches:
        return {"summary": "No matching jobs today. Add sources or skills and try again.", "picks": []}
    kept = len(matches) - len(added)
    task.say("Writing the reports")
    write_reports(matches, app.config, now.date(), today_part(app, now))
    return {
        "summary": picked(kept, len(added)),
        "picks": [pick(number, match, now.date()) for number, match in enumerate(matches[kept:], start=kept + 1)],
    }


def picked(kept: int, added: int) -> str:
    """What a run did to the day's picks, as run says it."""
    if kept:
        return f"Kept {count(kept, 'pick')} from earlier today, added {added}."
    return f"Added {count(added, 'pick')}."


def fetch(app: App, task: Task, sources: list) -> list[FetchResult]:
    """Fetch the sources and save their jobs, as hirejutsu fetch does."""
    task.say(f"Fetching from {count(len(sources), 'source')}")
    return fetch_all(sources, app.store, workers=app.config.section("fetch", FETCH_DEFAULTS)["workers"])
