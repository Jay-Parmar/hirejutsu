"""Health: the checks hirejutsu doctor makes, and a test message to the notify channels."""

from datetime import datetime

from ...doctor import OK, run_checks, source_available
from ...errors import HirejutsuError
from ...fetch_notes import refusal_advice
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
    ready = any(part == "config" and status == OK for status, part, _ in found)
    return {"checks": checks, "sources": source_history(request.app) if ready else []}


def source_history(app) -> list[dict]:
    """Last result and the change between complete refreshes of enabled sources."""
    try:
        enabled = {source.name: source for source in load_sources(app.config, app.client)}
    except HirejutsuError:
        # The sources check already describes invalid source or HTTP settings.
        return []
    now = datetime.now().astimezone()
    waiting = app.store.retry_times(now)
    rows = []
    for row in app.store.source_health():
        source = enabled.get(row["source"])
        if not source:
            continue
        available = source_available(source)
        complete = row["outcome"] == "ok"
        success = row["started_at"] if complete else row["previous_at"]
        change = row["found"] - row["previous_found"] if complete and row["previous_found"] is not None else None
        age = (now - datetime.fromisoformat(row["oldest"])).total_seconds() if row["oldest"] else None
        rows.append({
            "source": source.label or source.name,
            "status": "empty" if complete and row["found"] == 0 else row["outcome"],
            "retryable": available and row["outcome"] == "failed",
            "guidance": guidance(row["outcome"], row["error"]) if available else
                        "Install python-jobspy to refresh this board.",
            "last_complete": datetime.fromisoformat(success).astimezone().strftime("%d %b %Y %H:%M") if success else "",
            "found": row["found"] if row["outcome"] in ("ok", "partial") else None,
            "change": change,
            "oldest_hours": max(0, int(age / 3600)) if age is not None else None,
        })
        if available and row["outcome"] == "failed" and source.name in waiting:
            rows[-1]["retry_after"] = waiting[source.name].astimezone().strftime("%d %b %H:%M")
    return rows


def guidance(outcome: str, note: str) -> str:
    """Health gives next steps without exposing stored provider messages."""
    if outcome not in ("failed", "partial"):
        return ""
    if advice := refusal_advice(note):
        return advice
    if "asked hirejutsu to slow down" in note:
        return "The site asked for a pause. Wait until it ends before retrying."
    if outcome == "partial":
        return "Some results may be missing. The next run will check this source again."
    return "Check the source settings and retry."


@route("POST", "/api/health/retry")
def retry_sources(request: Request) -> dict:
    """Refresh failed sources without ranking or notifying."""
    task = request.server.tasks.start("Retry failed sources", retry)
    return {"task": task.view()}


def retry(app, task) -> dict:
    failed = app.store.failed_sources()
    pending = [source for source in load_sources(app.config, app.client) if source.name in failed]
    if not pending:
        return outcome("No failed sources to retry.")
    sources = [source for source in pending if source_available(source)]
    if not sources:
        return outcome("Install python-jobspy to retry the failed job boards.")
    results = fetch(app, task, sources)
    if fetch_problem(results):
        raise HirejutsuError("No source could be fetched. See Source history for next steps.")
    failed = sum(bool(result.error) for result in results)
    partial = sum(bool(result.warning) and not result.error for result in results)
    complete = len(results) - failed - partial
    summary = f"Refreshed {complete} of {count(len(results), 'source')} completely."
    if partial:
        summary += f" {partial} partial."
    if failed:
        summary += f" {failed} still failed."
    return outcome(summary, **fetched(app, results))


@route("POST", "/api/health/message")
def send_test_message(request: Request) -> dict:
    """Send a short test message to every notify channel that is on, as notify --test does."""
    sent = send_all(request.app.config, request.app.client, sample_message())
    if not sent:
        raise ApiError("Nothing sent. Turn on a channel under notify in config.yaml with enabled: true.")
    return {"sent": sent_to(sent)}
