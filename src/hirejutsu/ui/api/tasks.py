"""The background task, like a run, for the screen that started it and the header that says it runs."""

from ..routes import Request, route


@route("GET", "/api/task")
def task(request: Request) -> dict:
    """The task that runs now, or else the last one that ran, with its progress and what it came to."""
    last = request.server.tasks.last
    return {"task": last.view() if last else None}
