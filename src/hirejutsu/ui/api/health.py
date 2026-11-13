"""Health: the checks hirejutsu doctor makes, and a test message to the notify channels."""

from ...doctor import run_checks
from ..routes import Request, route


@route("GET", "/api/health")
def health(request: Request) -> dict:
    """Every check doctor makes, with its status and what to fix."""
    found = run_checks(request.app)
    return {"checks": [{"status": status, "part": part, "detail": detail} for status, part, detail in found]}
