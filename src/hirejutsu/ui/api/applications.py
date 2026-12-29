"""Prepare and review applications from the desktop."""

from datetime import datetime
from pathlib import Path

from ... import applications
from ...app import App
from ...errors import HirejutsuError
from ...models import Job
from ..routes import ApiError, Request, route
from ..tasks import Task
from .jobs import find

MESSAGES = {
    "applicant_needs_name_and_email": "Add your name and email in Your details.",
    "attachment_unavailable": "A planned document could not be read. Check it and prepare again.",
    "browser_unavailable": "The application browser could not open. Check Playwright and your browser settings.",
    "cover_letter_needs_review": "Check where the cover note belongs on the form.",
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


@route("GET", "/api/applications")
def inbox(request: Request) -> dict:
    app = request.app
    records = {record["job_id"]: record for record in app.store.application_plans(active_only=True)}
    jobs = {job.id: job for job in open_picks(app)}
    for job_id in records:
        if job_id not in jobs and (job := app.store.get_job(job_id)) is not None:
            jobs[job_id] = job
    return {"items": [row(job, records.get(job.id)) for job in jobs.values()]}


def row(job: Job, record: dict | None) -> dict:
    plan = record["plan"] if record else {}
    result = record["result"] if record else {}
    destination = applications.target_for(job.url)
    portal = plan.get("portal") or (destination[0] if destination else "")
    status = result.get("status", "unprepared" if portal else "unsupported")
    reason = result.get("reason")
    resume, cover = plan.get("resume"), plan.get("cover_letter")
    return {
        "id": job.id, "title": job.title, "company": job.company, "portal": portal, "status": status,
        "reason": message(reason) if reason else "", "running": record["running"] if record else False,
        "resume": Path(resume["path"]).name if resume else None,
        "cover_letter": Path(cover["path"]).name if cover else None,
        "questions": result.get("questions", []), "filled": result.get("filled", 0),
    }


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
    planned = {record["job_id"] for record in app.store.application_plans(active_only=True)}
    prepared = 0
    issues = []
    for job in open_picks(app):
        if job.id in planned or not applications.target_for(job.url):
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
