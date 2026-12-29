"""Prepare and review applications from the desktop."""

import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ... import applications, writing
from ...app import App
from ...applicant import load_applicant
from ...errors import HirejutsuError
from ...models import Job
from ...workday import hosted_job_link
from ..routes import ApiError, Request, route
from ..tasks import Task
from .jobs import find, workday_revision

PAGE_SIZE = 20
STAGES = {
    "prepare": ("unprepared",),
    "fill": ("prepared", "filling", "assisted"),
    "attention": ("needs_input", "needs_user", "blocked"),
    "review": ("ready_for_review",),
    "manual": ("unsupported",),
}

MESSAGES = {
    "applicant_needs_name_and_email": "Add your name and email in Your details.",
    "attachment_unavailable": "A planned document could not be read. Check it and prepare again.",
    "browser_unavailable": "The application browser could not open. Check Playwright and your browser settings.",
    "cover_letter_needs_review": "Check where the cover note belongs on the form.",
    "duplicate_application": "This posting already has a plan or was reviewed under another job. Check your saved jobs first.",
    "existing_resume": "The form already has a resume. Check it before submitting.",
    "form_filled": "Review the filled form in the application browser.",
    "form_changed": "The form changed while it was being filled. Check it before trying again.",
    "form_unavailable": "Open the application form or sign in in the browser.",
    "identity_mismatch": "The name or email on the form differs from Your details. Check the signed-in account.",
    "interrupted": "The earlier run was interrupted. Fill the form again to resume.",
    "invalid_applicant_profile": "Check the answers in Your details.",
    "invalid_fields": "Correct the fields the form flagged.",
    "job_already_reviewed": "This job is already marked in Jobs.",
    "navigation_failed": "The application page could not open.",
    "no_uploadable_resume": "Add a PDF or DOCX resume in Settings, or tailor one for this job.",
    "not_prepared": "Prepare this job before opening the form.",
    "plan_changed": "The posting, applicant details, or documents changed. Prepare it again.",
    "plan_changed_or_unavailable": "This plan changed or is already being filled. Refresh and try again.",
    "posting_closed": "This posting has closed.",
    "prepare_failed": "Check your resume, applicant details, and browser settings, then prepare again.",
    "required_fields": "Answer the remaining required questions before submitting.",
    "resume_needs_review": "Check that the application has the planned resume.",
    "runner_busy": "An application is open in the browser. Close it before filling another.",
    "tailored_files_outdated": "Open the job, tailor your resume again, then prepare the application.",
    "unexpected_destination": "The page opened a different posting. Open the job to check its link.",
    "unexpected_form_action": "The form points to a different posting. Check it in your browser.",
    "unknown_job": "This job is no longer saved.",
    "unrecognized_resume_field": "The resume field needs your attention in the browser.",
    "unrecognized_form": "Check the application form in the browser.",
    "unsupported_portal": "Open the job to review its application options.",
    "window_closed_before_review": "The application window closed before the form was ready.",
}


def message(reason: str) -> str:
    return MESSAGES.get(reason, "Check the job before trying again.")


def open_picks(app: App) -> list[Job]:
    today = datetime.now().astimezone().date()
    return [match.job for match in app.store.picks(today)
            if match.job.status in ("new", "saved") and match.job.closed_at is None]


def initial_stage(job: Job, destination: tuple[str, str] | None) -> tuple[str, str]:
    """Workday is ready for assisted filling without a hosted application plan."""
    if destination:
        return destination[0], "unprepared"
    if hosted_job_link(job.url):
        return "workday", "assisted"
    return "", "unsupported"


@route("GET", "/api/applications")
def inbox(request: Request) -> dict:
    app = request.app
    stage = request.query.get("stage", "all")
    if stage != "all" and stage not in STAGES:
        raise ApiError("Unknown application stage")
    page = request.query.get("page", "1")
    if not re.fullmatch(r"[0-9]{1,6}", page) or int(page) < 1:
        raise ApiError("Page must be a number from 1 to 999999")
    term = request.query.get("q", "")
    if len(term) > 256:
        raise ApiError("Search for up to 256 characters")
    term = term.strip().casefold()
    by_id = re.fullmatch(r"#([0-9]+)", term)
    today = datetime.now().astimezone().date()
    counts = dict.fromkeys(["all", *STAGES], 0)
    selected = []
    for item in app.store.application_index(today):
        if by_id and item["id"] != int(by_id[1]):
            continue
        portal, status = item["portal"], item["stage"]
        if not status:
            job = Job(item["source"], item["external_id"], item["title"], item["company"], item["url"])
            portal, status = initial_stage(job, applications.job_target(app, job))
        if term and not by_id:
            place = item["location"] or ("Remote" if item["remote"] else "")
            text = " ".join((item["title"], item["company"], place, portal or "")).casefold()
            if not all(word in text for word in term.split()):
                continue
        group = next((name for name, statuses in STAGES.items() if status in statuses), "attention")
        counts["all"] += 1
        counts[group] += 1
        if stage in ("all", group):
            selected.append(item["id"])

    pages = max(1, (len(selected) + PAGE_SIZE - 1) // PAGE_SIZE)
    number = min(int(page), pages)
    start = (number - 1) * PAGE_SIZE
    cards = app.store.application_cards(today, selected[start:start + PAGE_SIZE])
    applicant = None
    if any(record for _, record, _ in cards):
        try:
            applicant = applications.revision(asdict(load_applicant(app.config)))
        except (HirejutsuError, OSError, TypeError):
            pass
    return {
        "items": [row(app, job, record, score, applicant) for job, record, score in cards],
        "counts": counts, "page": number, "pages": pages, "page_size": PAGE_SIZE,
    }


def row(app: App, job: Job, record: dict | None, score: float | None, applicant: str | None) -> dict:
    plan = record["plan"] if record else {}
    result = record["result"] if record else {}
    destination = applications.job_target(app, job)
    portal, status = initial_stage(job, destination)
    portal = plan.get("portal") or portal
    status = result.get("status", status)
    reason = result.get("reason")
    resume, cover = plan.get("resume"), plan.get("cover_letter")
    changed = []
    comparison = []
    if plan:
        if not destination or plan.get("url") != destination[1]:
            changed.append("destination")
        if plan.get("posting_revision") != applications.revision([job.company, job.title, job.location, job.description]):
            changed.append("posting")
            if record.get("snapshot"):
                comparison = posting_changes(record["snapshot"], applications.posting_snapshot(job))
        if not applicant or plan.get("applicant_revision") != applicant:
            changed.append("applicant")
    return {
        "id": job.id, "title": job.title, "company": job.company, "portal": portal, "status": status,
        "location": job.location or ("Remote" if job.remote else ""), "score": score,
        "seen": job.last_seen.astimezone().date().isoformat() if job.last_seen else "",
        "destination": destination[1] if destination else "", "changed": changed,
        "posting_changes": comparison,
        "plan_revision": applications.revision(plan) if plan else None,
        "workday_revision": workday_revision(job) if status == "assisted" else None,
        "reason": message(reason) if reason else "", "running": record["running"] if record else False,
        "resume": Path(resume["path"]).name if resume else None,
        "cover_letter": Path(cover["path"]).name if cover else None,
        "questions": [{key: field[key] for key in ("id", "label", "kind", "options", "max_length", "truncated")
                       if key in field} for field in result.get("questions", [])],
        "filled": result.get("filled", 0),
        "question_types": [writing.category(field) for field in result.get("questions", [])],
        "answer_sources": [{key: source[key] for key in ("label", "confirmed_on") if key in source}
                           for source in result.get("answer_sources", [])],
    }


def posting_changes(before: dict, after: dict) -> list[dict]:
    """Show the first changed passage with a little surrounding text."""
    changes = []
    for key, old in before.items():
        new = after[key]
        if old == new:
            continue
        if max(len(old), len(new)) > 240:
            first = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
            start = max(0, first - 60)
            old, new = excerpt(old, start), excerpt(new, start)
        changes.append({"field": key, "before": old, "after": new})
    return changes


def excerpt(text: str, start: int) -> str:
    return ("..." if start else "") + text[start:start + 240] + ("..." if len(text) > start + 240 else "")


@route("POST", "/api/applications/<int:id>/prepare")
def prepare_job(request: Request) -> dict:
    job = find(request)
    try:
        applications.prepare(request.app, job.id)
    except applications.ApplicationBlocked as exc:
        raise ApiError(message(exc.reason)) from exc
    except OSError as exc:
        raise ApiError(message("attachment_unavailable")) from exc
    return {}


@route("POST", "/api/applications/prepare")
def prepare_today(request: Request) -> dict:
    app = request.app
    planned = {record["job_id"] for record in app.store.application_statuses()}
    prepared = 0
    issues = []
    for job in open_picks(app):
        if job.id in planned or not applications.job_target(app, job):
            continue
        try:
            applications.prepare(app, job.id)
        except applications.ApplicationBlocked as exc:
            issues.append(message(exc.reason))
        except HirejutsuError as exc:
            issues.append(str(exc))
        except OSError:
            issues.append(message("attachment_unavailable"))
        else:
            prepared += 1
    if issues and not prepared:
        raise ApiError(issues[0])
    return {"prepared": prepared, "issues": len(issues)}


@route("POST", "/api/applications/<int:id>/fill")
def fill_job(request: Request) -> dict:
    job = find(request)
    if request.app.store.application(job.id) is None:
        raise ApiError(message("not_prepared"))
    task = request.server.tasks.start("Fill application", lambda app, task: fill(app, task, job.id), job.id)
    return {"task": task.view()}


def fill(app: App, task: Task, job_id: int) -> dict:
    summary = "The application form was not filled."

    def handoff(result: dict) -> None:
        nonlocal summary
        summary = message(result.get("reason", ""))
        task.say(summary)

    try:
        applications.execute(app, job_id, handoff)
    except applications.ApplicationBlocked as exc:
        raise HirejutsuError(message(exc.reason)) from exc
    return {"summary": summary}
