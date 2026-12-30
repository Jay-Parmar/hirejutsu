"""Tracked applications, interview dates and employer history."""

from datetime import datetime
from functools import lru_cache

from ... import interviews
from ...applications import revision
from ...commands.track import timeline
from ...followups import FOLLOWED_UP
from ...outreach import EMAILED
from ...referrals import ASKED, company_key
from ...store import Store
from ..routes import ApiError, NotFound, Request, route
from .jobs import StaleAction

MOVES = {
    "saved": ["applied"],
    "applied": ["interview", "offer", "rejected", "saved"],
    "interview": ["offer", "rejected", "saved"],
    "offer": ["saved"],
    "rejected": ["saved"],
}
CARDS = """
    SELECT j.id, j.key, j.url, j.title, j.company, j.location, j.status, j.closed_at,
        COALESCE(j.status_at, j.first_seen) AS since, p.running, p.session,
        (SELECT MAX(id) FROM events WHERE job_id = j.id) AS last_event,
        EXISTS(SELECT 1 FROM events WHERE job_id = j.id
               AND status IN ('applied', 'interview', 'offer', 'rejected')) AS prior
    FROM jobs j LEFT JOIN application_plans p ON p.job_id = j.id
"""


def card(row) -> dict:
    """Keep the board light and bind each move to the posting and the latest activity."""
    blocked = ""
    if row["running"]:
        blocked = "Close the application window first."
    elif row["status"] == "saved" and (row["prior"] or row["closed_at"]):
        blocked = "Review the earlier application or closed posting in Jobs."
    return {
        "id": row["id"], "title": row["title"], "company": row["company"], "location": row["location"],
        "status": row["status"], "since": row["since"], "closed": bool(row["closed_at"]),
        "revision": revision(list(row)), "blocked": blocked, "moves": [] if blocked else MOVES.get(row["status"], []),
    }


def selected(request: Request, *, check: bool = False) -> dict:
    row = request.app.store.conn.execute(CARDS + " WHERE j.id = ?", (request.params["id"],)).fetchone()
    if row is None:
        raise NotFound("This job is no longer available.")
    job = card(row)
    if check:
        if request.text("revision") != job["revision"]:
            raise StaleAction("This application changed. Refresh before updating it.")
        if job["blocked"]:
            raise ApiError(job["blocked"])
    return job


@route("GET", "/api/pipeline")
def board(request: Request) -> dict:
    store = request.app.store
    rows = store.conn.execute(CARDS + " WHERE j.status NOT IN ('new', 'skipped') ORDER BY since DESC, j.id DESC")
    return {"jobs": [card(row) for row in rows],
            "upcoming": [{k: v for k, v in item.items() if k != "note"} for item in interviews.upcoming(store)]}


def activity(note: str) -> str:
    if note.startswith(EMAILED):
        return "Email"
    if ASKED.fullmatch(note):
        return "Referral"
    if note.startswith(FOLLOWED_UP):
        return "Follow-up"
    if note.startswith("Reply from "):
        return "Reply"
    if note.startswith("Snoozed "):
        return "Reminder"
    return ""


def employer(store: Store, job: dict) -> dict:
    """Group roles and recorded conversations using the same company names as referrals."""
    key = company_key(job["company"])
    if not key:
        return {"roles": [], "contacts": []}
    store.conn.create_function("company_key", 1, lru_cache(maxsize=512)(company_key), deterministic=True)
    rows = store.conn.execute(
        """
        SELECT j.id, j.title, j.status, j.company, e.at, e.note, e.status AS change
        FROM events e JOIN jobs j ON j.id = e.job_id WHERE company_key(j.company) = ?
        ORDER BY e.at DESC, e.id DESC
        """, (key,)
    )
    roles, contacts = {}, []
    for row in rows:
        number = row["id"]
        if number != job["id"] and number not in roles:
            roles[number] = {k: row[k] for k in ("id", "title", "company", "status", "at")}
        if row["change"] is None and (kind := activity(row["note"])):
            contacts.append({"id": number, "title": row["title"], "at": row["at"], "kind": kind, "note": row["note"]})
    return {"roles": list(roles.values()), "contacts": contacts}


@route("GET", "/api/pipeline/<int:id>")
def detail(request: Request) -> dict:
    job = selected(request)
    store = request.app.store
    events = timeline(store.history(job["id"]))
    return {
        "job": job, "upcoming": interviews.upcoming(store, job_id=job["id"]), "employer": employer(store, job),
        "events": [{"status": status, "at": at.isoformat(), "note": note, "kind": status or activity(note) or "Note"}
                   for status, at, note in reversed(events)],
    }


@route("POST", "/api/pipeline/<int:id>/move")
def move(request: Request) -> dict:
    store = request.app.store
    status = request.text("status")
    if request.body.get("confirmed") is not True:
        raise ApiError("Confirm the move first.")
    with store._write():
        job = selected(request, check=True)
        if status not in job["moves"]:
            raise ApiError("Choose an available stage for this job.")
        if status == "applied":
            if not store.record_assisted_application(store.get_job(job["id"])):
                raise StaleAction("Review this application in Jobs before changing its status.")
        else:
            store.set_status(job["id"], status)
    return {"id": job["id"], "status": status}


@route("POST", "/api/pipeline/<int:id>/rounds")
def schedule(request: Request) -> dict:
    store = request.app.store
    value = request.text("starts_at")
    try:
        when = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        raise ApiError("Choose a valid interview date and time.") from None
    replaces = request.body.get("replaces")
    if replaces is not None and (type(replaces) is not int or not 0 < replaces < 2**63):
        raise ApiError("Choose a scheduled round to replace.")
    with store._write():
        job = selected(request, check=True)
        event = interviews.schedule(store, job["id"], request.text("round"), when, request.text("note"),
                                    replaces=replaces)
    return {"id": event}


@route("POST", "/api/pipeline/<int:id>/rounds/<int:event>/cancel")
def cancel(request: Request) -> dict:
    store = request.app.store
    with store._write():
        job = selected(request, check=True)
        interviews.cancel(store, job["id"], request.params["event"])
    return {}
