"""Run: what hirejutsu run and watch do, started from the app and done in the background."""

import itertools
import threading
from datetime import datetime
from typing import Callable

from ... import alerts
from ...app import App
from ...commands.fetch import FETCH_DEFAULTS, days_ago
from ...commands.followups import today_part
from ...commands.report import todays_part
from ...config import Config
from ...daily import first_number, pick_today
from ...direct import add_companies
from ...errors import HirejutsuError
from ...followups import count
from ...models import Job
from ...notify import SENDERS, alert_message, channel_settings, picks_message, send_all
from ...pipeline import FetchResult, fetch_all, fetch_problem
from ...report import report_settings, save_reports, source_label, write_reports
from ...resume import load_profile
from ...sources import load_sources
from ...store import ACTIVE
from ..routes import ApiError, Request, route
from ..tasks import Task
from .today import pick

# The notify channels by their names in the config, as the app writes them.
CHANNELS = {"email": "email", "telegram": "Telegram", "discord": "Discord", "slack": "Slack", "ntfy": "ntfy"}


@route("GET", "/api/run")
def ready(request: Request) -> dict:
    """What the Run screen shows before anything runs: the notify channels new picks go to."""
    return {"channels": [CHANNELS[name] for name in channels_on(request.app.config)]}


@route("POST", "/api/run")
def run_now(request: Request) -> dict:
    """Start what hirejutsu run does. fetch false is like run --no-fetch, and notify false like --no-notify."""
    fetching, notify = flag(request, "fetch"), flag(request, "notify")
    name = "Run now" if fetching else "Pick again"
    task = request.server.tasks.start(name, lambda app, task: run(app, task, fetching, notify))
    return {"task": task.view()}


def flag(request: Request, name: str) -> bool:
    """A true or false field of the JSON body, true when it is left out."""
    value = request.body.get(name, True)
    if not isinstance(value, bool):
        raise ApiError(f"{name} must be true or false")
    return value


def run(app: App, task: Task, fetching: bool, notify: bool) -> dict:
    """hirejutsu run, with a line for each step and what it came to as data."""
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    # Like run, a mistake in the report formats stops it before anything is fetched.
    report_settings(app.config)
    found = {}
    if fetching:
        results = fetch(app, task, load_sources(app.config, app.client))
        found = fetched(app, results)
        problem = fetch_problem(results)
        if problem == "no_sources":
            return outcome("No matching jobs today. Add sources or skills and try again.", **found)
        if problem:
            raise HirejutsuError("No source could be fetched. Check Health or pick again without fetching.")
    task.say("Picking today's best")
    added = pick_today(app.store, app.config, profile, now)
    matches = app.store.picks(now.date())
    if not matches:
        return outcome("No matching jobs today. Add sources or skills and try again.", **found)
    kept = len(matches) - len(added)
    companies = [f"Added {company.name} ({company.key}) from a pick on {source_label(job.source)}."
                 for company, job in add_companies(app.config, added)]
    todo = today_part(app, now)
    task.say("Writing the reports")
    files = write_reports(matches, app.config, now.date(), todo)
    sent = []
    first = first_number(matches, added) if added else 1
    if added and notify and channels_on(app.config):
        task.say("Sending the new picks")
        sent = send_all(app.config, app.client, picks_message(added, now.date(), files, first, todo))
    picks = [pick(number, match, now.date()) for number, match in enumerate(added, start=first)]
    return outcome(picked(kept, len(added)), picks=picks, companies=companies, files=[str(path) for path in files],
                   sent=sent_to(sent), **found)


@route("POST", "/api/watch")
def watch_now(request: Request) -> dict:
    """Start what hirejutsu watch does. With notify false the new matches are sent nowhere."""
    notify = flag(request, "notify")
    task = request.server.tasks.start("Check for new jobs", lambda app, task: watch(app, task, notify))
    return {"task": task.view()}


def watch(app: App, task: Task, notify: bool) -> dict:
    """hirejutsu watch, with a line for each step and what it came to as data."""
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    formats = report_settings(app.config)["formats"]
    watched = alerts.load_settings(app.config)["sources"]
    found = [source for source in load_sources(app.config, app.client) if source.name in watched]
    if not found:
        raise HirejutsuError("Nothing to watch: none of the sources in alerts.sources is on. See 'hirejutsu sources'.")
    results = fetch(app, task, found)
    seen = fetched(app, results)
    if all(result.error for result in results):
        return outcome("No source could be fetched.", **seen)
    task.say("Looking for new matches")
    # The jobs this fetch saw for the first time get a first_seen after now.
    matches = alerts.pick_alerts(app.store, app.config, profile, now, since=now)
    if not matches:
        new = sum(result.added for result in results)
        return outcome(f"No new matches in {count(new, 'new job')}." if new else "No new jobs.", **seen)
    day = app.store.picks(now.date())
    first = first_number(day, matches)
    task.say("Writing the reports")
    files = save_reports(day, app.config, now.date(), formats, todays_part(app, now.date()))
    sent = []
    if notify and channels_on(app.config):
        task.say("Sending the new matches")
        sent = send_all(app.config, app.client, alert_message(matches, now))
    numbers = f"#{first}" if len(matches) == 1 else f"#{first} to #{first + len(matches) - 1}"
    picks = [pick(number, match, now.date()) for number, match in enumerate(matches, start=first)]
    return outcome(f"Added to today's picks as {numbers}.", picks=picks, files=[str(path) for path in files],
                   sent=sent_to(sent), **seen)


def outcome(summary: str, **parts) -> dict:
    """What a task came to, with every part the Run screen shows, empty when there is nothing to show."""
    return {"summary": summary, "picks": [], "sources": None, "paused": [], "closed": 0, "taken_down": [],
            "companies": [], "files": [], "sent": [], **parts}


def picked(kept: int, added: int) -> str:
    """What a run did to the day's picks, as run says it."""
    if kept:
        return f"Kept {count(kept, 'pick')} from earlier today, added {added}."
    return f"Added {count(added, 'pick')}."


def channels_on(config: Config) -> list[str]:
    """The notify channels that are on, by their names in the config."""
    return [name for name in SENDERS if channel_settings(config, name)["enabled"]]


def sent_to(results: list[tuple[str, str]]) -> list[dict]:
    """Each notify channel something was sent to, by the name the app gives it, and why it failed if it did."""
    return [{"channel": CHANNELS[name], "error": error} for name, error in results]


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
