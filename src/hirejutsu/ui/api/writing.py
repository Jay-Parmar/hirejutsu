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
    if set(request.body) - {"text", "rev", "evidence"}:
        raise ApiError("Choose one current question.")
    try:
        writing.save(request.app, [{"job": job.id, **request.body}], approve=True)
    except AgentError as exc:
        message = {
            "browser_closed": "Reopen this application to use your answer.",
            "answer_too_long": "Shorten your answer to fit the field.",
            "invalid_answer": "Write your answer first.",
            "invalid_evidence": "Refresh the supporting examples and check them again.",
        }.get(str(exc), "The question or application changed. Reload and check it again.")
        raise ApiError(message) from exc
    return {"approved": True}
