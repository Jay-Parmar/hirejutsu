"""The Jobs and Job screens: the jobs you marked, one job in full, and what you do with it."""

from ...commands.track import TRACKED, changed_at, local, place, tracked_jobs
from ...models import Job
from ...report import salary, source_label, web_link
from ...store import STATUSES
from ..routes import ApiError, NotFound, Request, route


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


@route("GET", "/api/jobs/<int:id>")
def details(request: Request) -> dict:
    """Everything saved about a job, as hirejutsu show prints it."""
    job = find(request)
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "url": web_link(job.url),
        "status": job.status,
        "since": local(job.status_at),
        "facts": facts(job),
        "description": job.description,
        "history": [{"at": local(at, "%Y-%m-%d %H:%M"), "status": status or "", "note": note}
                    for status, at, note in request.app.store.history(job.id)],
        "statuses": list(STATUSES),
    }


def find(request: Request) -> Job:
    """The job whose id is in the path."""
    job = request.app.store.get_job(request.params["id"])
    if job is None:
        raise NotFound(f"No job with id {request.params['id']}")
    return job


def facts(job: Job) -> list[list[str]]:
    """The facts hirejutsu show lists about a job, as label and value, leaving out the ones not known."""
    current = f"{job.status} since {local(job.status_at)}" if job.status_at else job.status
    remote = "" if job.remote is None else "yes" if job.remote else "no"
    pairs = [
        ("ID", str(job.id)),
        ("Status", current),
        ("Location", job.location),
        ("Remote", remote),
        ("Salary", salary(job)),
        ("Type", job.employment_type),
        ("Department", job.department),
        ("Posted", local(job.posted_at)),
        ("First seen", local(job.first_seen)),
        ("Last seen", local(job.last_seen)),
        ("Closed", local(job.closed_at)),
        ("Source", source_label(job.source)),
        ("Link", job.url),
    ]
    return [[label, value] for label, value in pairs if value]
