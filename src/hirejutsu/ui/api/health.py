"""Health: the checks hirejutsu doctor makes, and a test message to the notify channels."""

from ...doctor import run_checks
from ...notify import sample_message, send_all
from ..routes import ApiError, Request, route
from .run import sent_to


@route("GET", "/api/health")
def health(request: Request) -> dict:
    """Every check doctor makes, with its status and what to fix."""
    found = run_checks(request.app)
    return {"checks": [{"status": status, "part": part, "detail": detail} for status, part, detail in found]}


@route("POST", "/api/health/message")
def send_test_message(request: Request) -> dict:
    """Send a short test message to every notify channel that is on, as notify --test does."""
    sent = send_all(request.app.config, request.app.client, sample_message())
    if not sent:
        raise ApiError("Nothing sent. Turn on a channel under notify in config.yaml with enabled: true.")
    return {"sent": sent_to(sent)}
