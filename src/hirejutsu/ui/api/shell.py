"""What the page shell needs: the status area of the header."""

from datetime import datetime, timedelta

from ..routes import Request, route


@route("GET", "/api/status")
def status(request: Request) -> dict:
    """What the status area of the header says."""
    times =[datetime.fromisoformat(row["started_at"]) for row in request.app.store.last_fetches()]
    return {"fetched": fetched(max(times, default=None), datetime.now().astimezone())}


def fetched(at: datetime | None, now: datetime) -> str:
    """When jobs were last fetched, like "Jobs fetched today at 09:02", or that they never were."""
    if at is None:
        return "No jobs fetched yet"
    at = at.astimezone()
    if at.date() == now.date():
        day = "today"
    elif at.date() == now.date() - timedelta(days=1):
        day = "yesterday"
    else:
        day = f"on {at.day} {at:%B}"
    return f"Jobs fetched {day} at {at:%H:%M}"
