"""Run: what hirejutsu run and watch do, started from the app and done in the background."""

import itertools
import threading
from datetime import datetime
from typing import Callable

from ...app import App
from ...commands.fetch import FETCH_DEFAULTS, days_ago
from ...commands.followups import today_part
from ...daily import pick_today
from ...followups import count
from ...models import Job
from ...pipeline import FetchResult, fetch_all
from ...report import report_settings, source_label, write_reports
from ...resume import load_profile
from ...sources import load_sources
from ...store import ACTIVE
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
    found = fetched(app, fetch(app, task, load_sources(app.config, app.client)))
    task.say("Picking today's best")
    added = pick_today(app.store, app.config, profile, now)
    matches = app.store.picks(now.date())
    if not matches:
        return {**found, "summary": "No matching jobs today. Add sources or skills and try again.", "picks": []}
    kept = len(matches) - len(added)
    task.say("Writing the reports")
    write_reports(matches, app.config, now.date(), today_part(app, now))
    return {
        **found,
        "summary": picked(kept, len(added)),
        "picks": [pick(number, match, now.date()) for number, match in enumerate(matches[kept:], start=kept + 1)],
    }


def picked(kept: int, added: int) -> str:
    """What a run did to the day's picks, as run says it."""
    if kept:
        return f"Kept {count(kept, 'pick')} from earlier today, added {added}."
    return f"Added {count(added, 'pick')}."


def fetch(app: App, task: Task, sources: list) -> list[FetchResult]:
    """Fetch the sources and save their jobs as hirejutsu fetch does, with a line as each source is done."""
    task.say(f"Fetching from {count(len(sources), 'source')}")
    workers = app.config.section("fetch", FETCH_DEFAULTS)["workers"]
    results = fetch_all(told(task, sources), app.store, workers=workers)
    found = sum(result.found for result in results)
    task.say(f"Found {count(found, 'job')}, {sum(result.added for result in results)} new")
    return results


def fetched(app: App, results: list[FetchResult]) -> dict:
    """What a fetch found: how each source did, the sites being left alone and the postings taken down."""
    rows = [
        {"source": source_label(result.source), "found": result.found, "new": result.added,
         "seconds": f"{result.seconds:.1f}", "problem": result.error or result.warning}
        for result in sorted(results, key=lambda result: result.source)
    ]
    paused = app.client.pauses.current()
    return {
        "sources": rows,
        "paused": [f"{site} until {until.astimezone():%d %b %H:%M}" for site, until in paused.items()],
        "closed": sum(len(result.closed) for result in results),
        "taken_down": taken_down(results),
    }


def taken_down(results: list[FetchResult]) -> list[str]:
    """The jobs you are going for whose posting the fetch found taken down, as fetch names them."""
    today = datetime.now().astimezone().date()
    lines = []
    for result in sorted(results, key=lambda result: result.source):
        for job in result.closed:
            if job.status in ACTIVE:
                since = f" {days_ago(job.status_at, today)}" if job.status_at else ""
                lines.append(f"Taken down: {job.title} at {job.company} ({job.status}{since})")
    return lines


def told(task: Task, sources: list) -> list:
    """The sources, each of which adds a line to the task once it is fetched, like "Fetched Remote OK, 3 of 14"."""
    lock, done = threading.Lock(), itertools.count(1)

    def say(what: str) -> None:
        # Sources are fetched side by side, so two can be done at once.
        with lock:
            task.say(f"{what}, {next(done)} of {len(sources)}")

    return [Told(source, say) for source in sources]


class Told:
    """A source that says when it is fetched, as fetch_all only tells how each one did once all are done."""

    def __init__(self, source, say: Callable[[str], None]):
        self.source = source
        self.say = say

    def __getattr__(self, name: str):
        return getattr(self.source, name)

    def fetch(self) -> list[Job]:
        label = source_label(self.source.name)
        try:
            jobs = self.source.fetch()
        except Exception:
            self.say(f"Could not fetch {label}")
            raise
        self.say(f"Fetched {label}")
        return jobs
