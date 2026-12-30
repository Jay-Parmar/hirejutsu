"""Follow-ups: the day's to-do list, with a message drafted for each follow-up due."""

from dataclasses import asdict
from datetime import date, datetime, timedelta

from ... import followups
from ...applicant import load_applicant
from ...models import Job
from ...report import web_link
from ..routes import ApiError, Request, route
from .jobs import StaleAction, find
from .today import todo_list


@route("GET", "/api/followups")
def todo(request: Request) -> dict:
    """The day's to-do list as hirejutsu followups shows it, with the messages for the follow-ups due."""
    app = request.app
    now = datetime.now().astimezone()
    found = todo_list(app, app.store.picks(now.date()), now)
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    name = load_applicant(app.config).name
    followups.draft(found, name, followups.found_addresses(app.config.reports_dir))
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "count": followups.things_to_do(found.count),
        "unsigned": not name and any(step.text for due in found.due for step in due.steps),
        "apply": [{"number": number, **facts(match.job)} for number, match in found.picks],
        "asks": [{**facts(match.job), "person": person.name} for match, person in found.asks],
        "due": [reminders(due, settings, now.date()) for due in found.due],
        "quiet": [facts(job) for job in found.quiet],
    }


def facts(job: Job) -> dict:
    return {"id": job.id, "title": job.title, "company": job.company}


def reminders(due: followups.Due, settings: dict, today: date) -> dict:
    steps = []
    for item, draft in zip(due.followups, due.steps):
        target = item.who or "Application"
        step = {"key": item.key, "target": target}
        if item.done:
            step.update(note=followups.what_you_did(item), done=item.done.astimezone().date().isoformat())
        else:
            day = followups.due_date(item, settings["after_days"])
            if day <= today:
                step.update(asdict(draft))
                step["overdue"] = (today - day).days
            else:
                step.update(note=followups.what_you_did(item), snoozed=bool(item.until))
            step["due"] = day.isoformat()
            if day < date.max:
                step["earliest"] = (max(day, today) + timedelta(days=1)).isoformat()
        steps.append(step)
    return {**facts(due.job), "url": web_link(due.job.url), "steps": steps}


@route("GET", "/api/followups/<int:id>")
def for_job(request: Request) -> dict:
    """Include future reminders and recipients who may still reply."""
    app = request.app
    job = find(request)
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    history = app.store.followup_events(job.id).get(job.id, [])
    found = followups.open_followups(history, settings["after_days"])
    due = followups.Due(job, [item for item in found if not item.replied],
                        all(item.kind == "applied" for item in found))
    name = load_applicant(app.config).name
    address = followups.found_addresses(app.config.reports_dir).get(job.id, "") if due.plain else ""
    due.steps = [followups.step(due, item, name, address) for item in due.followups]
    result = reminders(due, settings, datetime.now().astimezone().date())
    result["unsigned"] = not name and any(step.get("text") for step in result["steps"])
    return result


@route("POST", "/api/followups/<int:id>/done")
def done(request: Request) -> dict:
    return record(request, "done")


@route("POST", "/api/followups/<int:id>/snooze")
def snooze(request: Request) -> dict:
    return record(request, "snooze")


@route("POST", "/api/followups/<int:id>/reply")
def reply(request: Request) -> dict:
    return record(request, "reply")


def record(request: Request, action: str) -> dict:
    job = find(request)
    expected = {"step", "until"} if action == "snooze" else {"step"}
    if request.body.keys() != expected or not request.text("step"):
        raise ApiError("Choose one follow-up step.")
    settings = request.app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    try:
        note = followups.record_action(request.app.store, job.id, settings, action, request.text("step"),
                                       datetime.now().astimezone(), request.text("until"))
    except followups.StaleFollowup:
        raise StaleAction("This follow-up changed. Check the refreshed list.") from None
    return {"id": job.id, "note": note}
