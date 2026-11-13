"""Setup: what a new user needs before the first picks, a config and a resume hirejutsu can read."""

from ...config import CONFIG_NAME, Config
from ...errors import HirejutsuError
from ...resume import load_profile
from ..routes import Request, route


@route("GET", "/api/setup")
def setup(request: Request) -> dict:
    """Whether a new user needs the setup, where the data folder is and what was read from the resume."""
    app = request.app
    resume = read_resume(app.config)
    return {"needed": not (app.home / CONFIG_NAME).exists() or not resume["read"], "folder": str(app.home),
            "resume": resume}


def read_resume(config: Config) -> dict:
    """The resume's file name and what was read from it, or why it can't be read. One not there yet has no problem."""
    path = config.path(config.get("resume", "resume.pdf"))
    if not path.exists():
        return {"name": path.name, "read": False, "problem": ""}
    try:
        profile = load_profile(config)
    except HirejutsuError as exc:
        return {"name": path.name, "read": False, "problem": str(exc)}
    return {"name": path.name, "read": True, "skills": profile.skills, "titles": profile.titles,
            "years": profile.years}
