"""Review writing suggestions for a single live application."""

from ... import writing
from ...agent_common import AgentError
from ..routes import ApiError, Request, route
from .jobs import find


@route("GET", "/api/applications/<int:id>/writing")
def review(request: Request) -> dict:
    job = find(request)
    return writing.review(request.app, job.id)


@route("POST", "/api/applications/<int:id>/writing")
def approve(request: Request) -> dict:
    job = find(request)
    if set(request.body) - {"text", "rev", "evidence", "remember"}:
        raise ApiError("Choose one current question.")
    answer = dict(request.body)
    remember = answer.pop("remember", False)
    try:
        writing.save(request.app, [{"job": job.id, **answer}], approve=True, remember=remember)
    except AgentError as exc:
        message = {
            "browser_closed": "Reopen this application to use your answer.",
            "answer_too_long": "Shorten your answer to fit the field.",
            "invalid_answer": "Write your answer first.",
            "invalid_evidence": "Refresh the supporting examples and check them again.",
            "cannot_remember": "Only general experience answers can be saved for reuse. Uncheck the box to use once.",
        }.get(str(exc), "The question or application changed. Reload and check it again.")
        raise ApiError(message) from exc
    return {"approved": True}


@route("POST", "/api/applications/<int:id>/writing/forget")
def forget(request: Request) -> dict:
    job = find(request)
    if set(request.body) != {"rev"}:
        raise ApiError("Choose one saved suggestion.")
    try:
        writing.forget(request.app, job.id, request.text("rev"))
    except AgentError as exc:
        raise ApiError("This suggestion changed. Reload to check it again.") from exc
    return {"forgotten": 1}


@route("POST", "/api/writing/forget")
def forget_all(request: Request) -> dict:
    if set(request.body) != {"all"} or request.body["all"] is not True:
        raise ApiError("Confirm removal of all saved suggestions.")
    with request.app.store.conn as conn:
        return {"forgotten": conn.execute("DELETE FROM writing_memory").rowcount}
