"""The Jobs and Job screens: the jobs you marked, one job in full, and what you do with it."""

from datetime import datetime

from ...app import App
from ...commands.fit import resume_line, title_line, years_line
from ...commands.track import TRACKED, changed_at, local, note_reason, place, tracked_jobs
from ...daily import candidates, ranking_settings
from ...errors import HirejutsuError
from ...fill import NAMES, posting, saved_link
from ...fit import OTHER, fits, resume_texts
from ...models import Job
from ...ranking import breakdown
from ...report import salary, source_label, web_link
from ...resume import load_profile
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
        "form": form(request.app, job),
    }


def form(app: App, job: Job) -> str:
    """The name of the form the job's application is on, like Lever, or "" when hirejutsu fill can't fill it."""
    found = form_link(app, job)[1]
    return NAMES[found[0]] if found else ""


def form_link(app: App, job: Job) -> tuple[str, tuple[str, str] | None]:
    """The link hirejutsu fill opens for the job, and what posting says of it: the form and the job's id there."""
    try:
        link = saved_link(app.config, job)
    except HirejutsuError:
        # A companies file that can't be read still leaves the job's own link.
        link = job.url
    # Only a web link opens in the window, as only those open from the app.
    return link, posting(link) if web_link(link) != "#" else None


@route("GET", "/api/jobs/<int:id>/match")
def match(request: Request) -> dict:
    """How the job scores and which filters it passes, as explain shows, and how your resume fits it, as fit shows."""
    job = find(request)
    app = request.app
    now = datetime.now().astimezone()
    profile = load_profile(app.config)
    result = breakdown(job, candidates(app.store, now), profile, ranking_settings(app.config), now)
    ranked = fits(job, resume_texts(app.config, profile), profile.skills)
    best = ranked[0]
    return {
        "score": result.score,
        "parts": [{"name": name, "score": value, "weight": result.weights[name]}
                  for name, value in result.parts.items()],
        "checks": [{"name": name, "problem": problem} for name, problem in result.checks],
        "reasons": result.reasons,
        "resume": resume_line(ranked),
        "shown": [{"skill": skill, "line": line} for skill, line in best.shown],
        # Like fit, a skill from no part of the post in particular gets no label.
        "missing": [{"skill": skill, "part": "" if part == OTHER else part} for skill, part in best.missing],
        "years": years_line(job, profile.years),
        "title": title_line(result.parts["title"], profile.titles),
    }


@route("POST", "/api/jobs/<int:id>/status")
def set_status(request: Request) -> dict:
    """Mark a job. A skip can come with a reason, kept as a note the way skip --reason keeps it."""
    job = find(request)
    status = request.text("status")
    request.app.store.set_status(job.id, status)
    if status == "skipped":
        note_reason(request.app.store, job.id, request.text("reason"))
    return {"id": job.id, "status": status}


@route("POST", "/api/jobs/<int:id>/notes")
def add_note(request: Request) -> dict:
    """Note something about a job without changing its status."""
    job = find(request)
    text = request.text("text").strip()
    if not text:
        raise ApiError("Write the note first")
    request.app.store.add_note(job.id, text)
    return {"id": job.id}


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
