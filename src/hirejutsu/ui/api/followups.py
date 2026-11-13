"""Follow-ups: the day's to-do list, with a message drafted for each follow-up due."""

from dataclasses import asdict
from datetime import datetime

from ... import followups
from ...applicant import load_applicant
from ...models import Job
from ...report import web_link
from ..routes import Request, route
from .jobs import find
from .today import todo_list


@route("GET", "/api/followups")
def todo(request: Request) -> dict:
    """The day's to-do list as hirejutsu followups shows it, with the messages for the follow-ups due."""
    app = request.app
    now = datetime.now().astimezone()
    found = todo_list(app, app.store.picks(now.date()), now)
    name = load_applicant(app.config).name
    followups.draft(found, name, followups.found_addresses(app.config.reports_dir))
    return {
        "date": f"{now:%A}, {now.day} {now:%B}",
        "count": followups.things_to_do(len(found.picks) + len(found.asks) + len(found.due)),
        "unsigned": not name and any(step.text for due in found.due for step in due.steps),
        "apply": [{"number": number, **facts(match.job)} for number, match in found.picks],
        "asks": [{**facts(match.job), "person": person.name} for match, person in found.asks],
        "due": [{**facts(due.job), "url": web_link(due.job.url), "steps": [asdict(step) for step in due.steps]}
                for due in found.due],
        "quiet": [facts(job) for job in found.quiet],
    }


def facts(job: Job) -> dict:
    return {"id": job.id, "title": job.title, "company": job.company}


@route("POST", "/api/followups/<int:id>/done")
def done(request: Request) -> dict:
    """Note that you followed up on a job, as followups done does."""
    job = find(request)
    request.app.store.add_note(job.id, followups.FOLLOWED_UP)
    return {"id": job.id}
