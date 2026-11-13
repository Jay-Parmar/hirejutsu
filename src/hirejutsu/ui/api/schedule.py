"""Schedule: running hirejutsu by itself every morning and the watch every few hours, as hirejutsu schedule does."""

from ... import runlog, schedule
from ..routes import Request, route


@route("GET", "/api/schedule")
def status(request: Request) -> dict:
    """What schedule status shows: the next and last run of the daily run and of the watch, and the newest log."""
    log = runlog.latest(request.app.config.logs_dir)
    return {
        "daily": schedule.status(),
        "watch": schedule.watch_status(),
        "log": {"name": log.name, "lines": runlog.tail(log)} if log else None,
    }
