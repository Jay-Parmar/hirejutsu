"""The Jobs and Job screens: the jobs you marked, one job in full, and what you do with it."""

from ...commands.track import TRACKED, changed_at, local, place, tracked_jobs
from ...models import Job
from ..routes import ApiError, Request, route


@route("GET", "/api/jobs")
def tracked(request: Request) -> dict:
    """The jobs you marked, latest change first, with the status and the words asked for."""
    status = request.query.get("status", "")
    if status and status not in TRACKED:
        raise ApiError(f"Unknown status '{status}'. Use one of: {', '.join(TRACKED)}")
    words = request.query.get("q", "").lower().split()
    jobs = [job for job in tracked_jobs(request.app.store, [status] if status else None) if found(job, words)]
    return {"jobs": [row(job) for job in jobs], "statuses": list(TRACKED)}


def found(job: Job, words: list[str]) -> bool:
    """True when each of the words is in the job's title, company or place."""
    text = f"{job.title} {job.company} {place(job)}".lower()
    return all(word in text for word in words)


def row(job: Job) -> dict:
    """A job as a row of the Jobs screen."""
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "place": place(job),
        "status": job.status,
        "since": local(changed_at(job)),
        "note": job.note,
    }
