"""Schedule: running hirejutsu by itself every morning and the watch every few hours, as hirejutsu schedule does."""

import argparse
from datetime import time

from ... import runlog, schedule
from ...commands.schedule import clock, hours
from ..routes import ApiError, Request, route


@route("GET", "/api/schedule")
def status(request: Request) -> dict:
    """What schedule status shows: the next and last run of the daily run and of the watch, and the newest log."""
    log = runlog.latest(request.app.config.logs_dir)
    return {
        "daily": schedule.status(),
        "watch": schedule.watch_status(),
        "log": {"name": log.name, "lines": runlog.tail(log)} if log else None,
        # Only Task Scheduler can wake the PC to run.
        "wake": schedule.WINDOWS,
    }


@route("GET", "/api/schedule/daily/preview")
def daily_preview(request: Request) -> dict:
    """What schedule show prints: the task the daily run would add, or its crontab line on macOS and Linux."""
    return {"preview": schedule.preview(request.app.home, *daily(request.query))}


@route("GET", "/api/schedule/watch/preview")
def watch_preview(request: Request) -> dict:
    """What schedule watch --show prints: the task the watch would add, or its crontab line."""
    return {"preview": schedule.watch_preview(request.app.home, *watch(request.query))}


@route("POST", "/api/schedule/daily")
def install_daily(request: Request) -> dict:
    """Run hirejutsu by itself from now on, as schedule install does, in place of an earlier daily run."""
    at, weekdays, wake = daily(request.body)
    schedule.install(request.app.home, at, weekdays, wake)
    return {"message": f"hirejutsu will run every {'weekday' if weekdays else 'day'} at {at:%H:%M}."}


@route("POST", "/api/schedule/daily/remove")
def remove_daily(request: Request) -> dict:
    """Stop the daily run. The watch stays as it is."""
    removed = schedule.remove()
    return {"message": "Removed the daily run." if removed else "The daily run is not scheduled, nothing to remove."}


@route("POST", "/api/schedule/watch")
def install_watch(request: Request) -> dict:
    """Check for new jobs every few hours from now on, as schedule watch does, in place of an earlier watch."""
    start, end, every = watch(request.body)
    schedule.install_watch(request.app.home, start, end, every)
    hours_between = "hour" if every == 1 else f"{every} hours"
    return {"message": f"hirejutsu will check for new jobs every {hours_between} from {start:%H:%M} to {end:%H:%M}."}


@route("POST", "/api/schedule/watch/remove")
def remove_watch(request: Request) -> dict:
    """Stop the watch. The daily run stays as it is."""
    removed = schedule.remove_watch()
    return {"message": "Removed the watch." if removed else "The watch is not scheduled, nothing to remove."}


def daily(values: dict) -> tuple[time, bool, bool]:
    """The time, weekdays and wake of the daily run asked for, with the defaults of schedule install."""
    return time_of(values, "time", "09:00"), yes(values, "weekdays"), yes(values, "wake")


def watch(values: dict) -> tuple[time, time, int]:
    """The first and last check of the day and the hours between checks, with the defaults of schedule watch."""
    start, end = time_of(values, "from", "08:00"), time_of(values, "to", "21:00")
    if end < start:
        raise ApiError("To has to be later than from")
    return start, end, read(hours, values.get("every", "3"))


def time_of(values: dict, name: str, default: str) -> time:
    """A time of day like 07:30."""
    return read(clock, values.get(name, default))


def yes(values: dict, name: str) -> bool:
    """A yes or no, true or false in a JSON body or a query, and no when it is left out."""
    value = values.get(name, False)
    if isinstance(value, bool):
        return value
    if value not in ("true", "false"):
        raise ApiError(f"{name} must be true or false")
    return value == "true"


def read(parse, value):
    """A value read the way the schedule command reads its options, with its message when it is no good."""
    try:
        return parse(value if isinstance(value, str) else str(value))
    except argparse.ArgumentTypeError as exc:
        raise ApiError(str(exc)) from None
