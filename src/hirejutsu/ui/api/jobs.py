"""Search, track and inspect jobs."""

import re
from datetime import datetime, timezone

from ... import applications, saved_searches
from ...app import App
from ...application_history import record_applied
from ...commands.fit import resume_line, title_line, years_line
from ...commands.track import TRACKED, changed_at, local, note_reason, place, timeline, tracked_jobs
from ...daily import candidates, ranking_settings
from ...destinations import manual_destination
from ...errors import HirejutsuError
from ...fill import NAMES, assisted, posting, saved_link
from ...fit import OTHER, fits, resume_texts
from ...job_search import cursor_for, search_cursor
from ...models import Job
from ...ranking import breakdown
from ...report import salary, source_label, web_link
from ...resume import load_profile
from ...skips import skipped_note
from ...store import AGE_WINDOWS, STATUSES
from ...workday import hosted_job_link
from ..routes import ApiError, NotFound, Request, route

PAGE_SIZE = 50
MANUAL_PORTALS = {"workable": "Workable", "smartrecruiters": "SmartRecruiters", "recruitee": "Recruitee"}


@route("POST", "/api/jobs/record-applied")
def add_application(request: Request) -> dict:
    """Record an application sent outside Hirejutsu. No forms are filled or submitted."""
    selected = request.body.get("job_id")
    if "job_id" in request.body and (type(selected) is not int or not 0 < selected < 10**18):
        raise ApiError("Choose a saved job before logging this application.")
    job, recorded = record_applied(
        request.app.store, title=request.text("title"), company=request.text("company"),
        url=request.text("url"), note=request.text("note"),
        applied_on=request.text("date"), channel=request.text("channel"), expected_id=selected,
    )
    return {"id": job.id, "recorded": recorded}


@route("GET", "/api/jobs")
def tracked(request: Request) -> dict:
    """List tracked jobs by default or search all postings by page."""
    all_jobs = request.query.get("scope") == "all"
    if all_jobs:
        return search(request)
    status = request.query.get("status", "")
    if status and status not in TRACKED:
        raise ApiError(f"Unknown status '{status}'. Use one of: {', '.join(TRACKED)}")
    query = request.query.get("q", "")
    words = query.lower().split()
    jobs = [job for job in tracked_jobs(request.app.store, [status] if status else None) if found(job, words)]
    return {"jobs": [row(job) for job in jobs], "statuses": list(TRACKED)}


def filters(values: dict) -> dict:
    query = values.get("q", "")
    status = values.get("status", "")
    if status and status not in STATUSES:
        raise ApiError(f"Unknown status '{status}'. Use one of: {', '.join(STATUSES)}")
    if len(query) > 256:
        raise ApiError("Search for up to 256 characters")
    age = values.get("age", "")
    if age and age not in AGE_WINDOWS:
        raise ApiError("Use posted24, seen24 or posted7 for age, or leave it empty")
    for flag in ("remote", "open"):
        if values.get(flag, "") not in ("", "1"):
            raise ApiError(f"Use {flag}=1 or leave it empty")
    return dict(query=query.strip(), status=status, age=age, remote_only=values.get("remote") == "1",
                open_only=values.get("open") == "1")


def search(request: Request) -> dict:
    value = request.query.get("page", "1")
    if not re.fullmatch(r"[0-9]{1,6}", value) or int(value) < 1:
        raise ApiError("Page must be a number from 1 to 999999")
    options = filters(request.query)
    age = options["age"]
    for bound in ("since", "through"):
        if bound in request.query:
            number = request.query[bound]
            if not re.fullmatch(r"[0-9]{1,18}", number):
                raise ApiError("Invalid discovery ID")
            options[f"{bound}_id"] = int(number)
    page = int(value)
    if "before" in request.query and "after" in request.query:
        raise ApiError("Choose one search direction")
    try:
        before = search_cursor(request.query["before"]) if "before" in request.query else None
        after = search_cursor(request.query["after"]) if "after" in request.query else None
    except ValueError:
        raise ApiError("Invalid search cursor") from None
    if before and before[0] is None:
        raise ApiError("Invalid previous page")
    jobs, total, start = request.app.store.search_window(
        **options, limit=PAGE_SIZE, offset=0 if after else (page - 1) * PAGE_SIZE,
        before=before, after=after, now=datetime.now(timezone.utc),
    )
    data = {
        "jobs": [{**row(job), "closed": job.closed_at is not None, "posted": local(job.posted_at, "%Y-%m-%d %H:%M")}
                 for job in jobs],
        "statuses": list(STATUSES),
        "page": page,
        "page_size": PAGE_SIZE,
        "start": start,
        "total": total,
    }
    if jobs:
        data["page"] = 1 + start // PAGE_SIZE
        if start:
            data["previous_before"] = cursor_for(jobs[0], age)
        if start + len(jobs) < total:
            data["next_after"] = cursor_for(jobs[-1], age)
    return data


@route("GET", "/api/jobs/searches")
def list_searches(request: Request) -> dict:
    searches = []
    for item, count, through in saved_searches.summaries(request.app.store, datetime.now(timezone.utc)):
        searches.append({
            "id": item.id, "name": item.name, "new": count, "seen": item.seen, "through": through,
            "filters": {"q": item.query, "status": item.status, "age": item.age,
                        "remote": "1" if item.remote_only else "", "open": "1" if item.open_only else ""},
        })
    return {"searches": searches}


@route("POST", "/api/jobs/searches")
def save_search(request: Request) -> dict:
    values = {key: request.text(key) for key in ("q", "status", "age", "remote", "open")}
    number = saved_searches.create(request.app.store, request.text("name"), **filters(values))
    return {"id": number}


@route("POST", "/api/jobs/searches/<int:id>/seen")
def mark_search_seen(request: Request) -> dict:
    through = request.body.get("through")
    if type(through) is not int or not 0 < through < 10**18:
        raise ApiError("Choose the latest matching discovery.")
    saved_searches.mark_seen(request.app.store, request.params["id"], through)
    return {}


@route("POST", "/api/jobs/searches/<int:id>/remove")
def remove_search(request: Request) -> dict:
    saved_searches.remove(request.app.store, request.params["id"])
    return {}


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
    link, found = form_link(request.app, job)
    active = job.closed_at is None and job.status in ("new", "saved")
    can_assist = active and found is not None and assisted(link, found)
    manual = manual_destination(job.url) if active else None
    return {
        "id": job.id,
        "title": job.title,
        "company": job.company,
        "url": web_link(job.url),
        "status": job.status,
        "closed": job.closed_at is not None,
        "can_prepare": active and applications.target_for(link) is not None,
        "can_assist": can_assist,
        "manual_portal": MANUAL_PORTALS[manual[0]] if manual else "",
        "prior_application": request.app.store.prior_application(job.url) if manual else None,
        "workday_revision": workday_revision(job) if can_assist and found[0] == "workday" else None,
        "since": local(job.status_at),
        "facts": facts(job),
        "description": job.description,
        "receipts": [
            {**receipt, "at": local(receipt["at"], "%Y-%m-%d %H:%M"), "url": web_link(receipt["url"] or "")}
            for receipt in request.app.store.receipts(job.id)
        ],
        "history": [{"at": local(at, "%Y-%m-%d %H:%M"), "status": status or "", "note": note}
                    for status, at, note in timeline(request.app.store.history(job.id))],
        "statuses": list(STATUSES),
        "form": NAMES[found[0]] if found else "",
    }


def workday_revision(job: Job) -> str:
    """Bind a fill button to the posting shown when it was rendered."""
    return applications.revision([job.key, job.title, job.company, job.location, job.url])


def form_link(app: App, job: Job) -> tuple[str, tuple[str, str] | None]:
    """The link hirejutsu fill opens for the job, and what posting says of it: the form and the job's id there."""
    try:
        link = saved_link(app.config, job)
    except (HirejutsuError, ValueError):
        # A companies file that can't be read still leaves the job's own link.
        link = job.url
    # Only a web link opens in the window, as only those open from the app.
    if workday := hosted_job_link(link):
        return workday, posting(workday)
    try:
        found = posting(link) if web_link(link) != "#" else None
    except ValueError:
        found = None
    # Never treat a Workday sign-in or board link as an individual posting.
    return link, None if found and found[0] == "workday" else found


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
    plan = None
    if "confirm_plan" in request.body:
        record = request.app.store.application(job.id)
        if not record or request.text("confirm_plan") != applications.revision(record["plan"]):
            raise ApiError("The plan changed. Check the application again.")
        plan = record["plan"]
    undoable = request.body.get("undoable", False)
    if not isinstance(undoable, bool):
        raise ApiError("undoable must be true or false")
    reason = request.text("reason").strip() if status == "skipped" else ""
    result = {"id": job.id, "status": status}
    if "workday_revision" in request.body:
        if status != "applied" or undoable or plan is not None:
            raise ApiError("Only record a Workday submission after reviewing the form.")
        _, found = form_link(request.app, job)
        if not found or found[0] != "workday" or request.text("workday_revision") != workday_revision(job):
            raise StaleAction("This Workday job changed. Reopen the posting before marking it.")
        if not request.app.store.record_assisted_application(job):
            raise StaleAction("This Workday job changed or was already handled. Check its history.")
    elif undoable:
        # Keep a skip and its reason in the same event so Undo covers both.
        note = skipped_note(reason) if reason else None
        result["event_id"] = request.app.store.set_status(job.id, status, note, confirm_plan=plan, undoable=True)
    else:
        request.app.store.set_status(job.id, status, confirm_plan=plan)
        note_reason(request.app.store, job.id, reason)
    return result


class StaleAction(ApiError):
    status = 409


@route("POST", "/api/jobs/<int:id>/undo")
def undo_status(request: Request) -> dict:
    """Reverse a Today action while it is still the latest change."""
    job = find(request)
    event_id = request.body.get("event_id")
    if type(event_id) is not int or not 0 < event_id < 2**63:
        raise ApiError("Give a valid event ID.")
    status = request.app.store.undo_status(job.id, event_id)
    if status is None:
        raise StaleAction("This job changed. Refresh Today to see its current status.")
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
    """Keep missing salary and publication details visible alongside first discovery."""
    current = f"{job.status} since {local(job.status_at)}" if job.status_at else job.status
    remote = "" if job.remote is None else "yes" if job.remote else "no"
    pairs = [
        ("ID", str(job.id)),
        ("Status", current),
        ("Location", job.location),
        ("Remote", remote),
        ("Salary", salary(job) or "Not listed"),
        ("Type", job.employment_type),
        ("Department", job.department),
        ("Posted", local(job.posted_at) or "Unknown"),
        ("First seen", local(job.first_seen)),
        ("Last seen", local(job.last_seen)),
        ("Closed", local(job.closed_at)),
        ("Source", source_label(job.source)),
        ("Link", job.url),
    ]
    return [[label, value] for label, value in pairs if value]
