"""Health: the checks hirejutsu doctor makes, and a test message to the notify channels."""

from datetime import datetime

from ...doctor import OK, run_checks
from ...errors import HirejutsuError
from ...followups import count
from ...notify import sample_message, send_all
from ...pipeline import fetch_problem
from ...sources import load_sources
from ..routes import ApiError, Request, route
from .run import fetch, fetched, outcome, sent_to


@route("GET", "/api/health")
def health(request: Request) -> dict:
    """Every check doctor makes, with its status and what to fix."""
    found = run_checks(request.app)
    checks = [{"status": status, "part": part, "detail": detail} for status, part, detail in found]
    ready = any(part == "sources" and status == OK for status, part, _ in found)
    return {"checks": checks, "sources": source_history(request.app) if ready else []}


def source_history(app) -> list[dict]:
    """Last result and the change between complete refreshes of enabled sources."""
    enabled = {source.name: source.label or source.name for source in load_sources(app.config, app.client)}
    now = datetime.now().astimezone()
    rows = []
    for row in app.store.source_health():
        if row["source"] not in enabled:
            continue
        complete = row["outcome"] == "ok"
        success = row["started_at"] if complete else row["previous_at"]
        change = row["found"] - row["previous_found"] if complete and row["previous_found"] is not None else None
        age = (now - datetime.fromisoformat(row["oldest"])).total_seconds() if row["oldest"] else None
        rows.append({
            "source": enabled[row["source"]],
            "status": "empty" if complete and row["found"] == 0 else row["outcome"],
            "last_complete": datetime.fromisoformat(success).astimezone().strftime("%d %b %Y %H:%M") if success else "",
            "found": row["found"] if row["outcome"] in ("ok", "partial") else None,
            "change": change,
            "oldest_hours": max(0, int(age / 3600)) if age is not None else None,
        })
    return rows


@route("POST", "/api/health/retry")
def retry_sources(request: Request) -> dict:
    """Refresh failed sources without ranking or notifying."""
    task = request.server.tasks.start("Retry failed sources", retry)
    return {"task": task.view()}


def retry(app, task) -> dict:
    failed = app.store.failed_sources()
    sources = [source for source in load_sources(app.config, app.client) if source.name in failed]
    if not sources:
        return outcome("No failed sources to retry.")
    results = fetch(app, task, sources)
    if fetch_problem(results):
        raise HirejutsuError("No source could be fetched. Check the source settings and try again later.")
    recovered = sum(not result.error for result in results)
    return outcome(f"Refreshed {recovered} of {count(len(results), 'source')}.", **fetched(app, results))


@route("POST", "/api/health/message")
def send_test_message(request: Request) -> dict:
    """Send a short test message to every notify channel that is on, as notify --test does."""
    sent = send_all(request.app.config, request.app.client, sample_message())
    if not sent:
        raise ApiError("Nothing sent. Turn on a channel under notify in config.yaml with enabled: true.")
    return {"sent": sent_to(sent)}
