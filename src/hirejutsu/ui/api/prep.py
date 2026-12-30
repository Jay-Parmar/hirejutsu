"""Preview practice questions or write an interview prep pack for one job."""

from dataclasses import asdict
from datetime import datetime

from ... import prep, referrals
from ...commands.prep import build_pack, preview
from ...desktop import open_url
from ..routes import Request, route
from .files import written
from .jobs import find


@route("GET", "/api/jobs/<int:id>/practice")
def practice(request: Request) -> dict:
    """Show upcoming rounds and resume examples without writing a report."""
    result = preview(request.app, find(request))
    return {**asdict(result), "source": result.source}


@route("POST", "/api/jobs/<int:id>/prep")
def prep_job(request: Request) -> dict:
    """Write the job's prep pack and open its page in your browser, as hirejutsu prep --open does."""
    job = find(request)
    pack = build_pack(request.app, job)
    paths = prep.save_pages(pack, request.app.config, datetime.now().astimezone().date())
    page = next(path for path in paths if path.suffix == ".html")
    open_url(page.as_uri())
    return {"lines": in_short(pack), "files": written(request, paths), "folder": str(page.parent)}


def in_short(pack: prep.Pack) -> list[str]:
    """What prep says of a pack: how much of the job your resume shows, the stories, the gaps and who you know."""
    missing = prep.gaps(pack.evidence)
    if pack.evidence:
        shown = len(pack.evidence) - len(missing)
        lines = [f"Your resume shows {shown} of the {len(pack.evidence)} skills they ask for"]
    else:
        lines = [prep.NO_SKILLS]
    if pack.stories:
        lines.append("Stories to prepare: " + ", ".join(skill for skill, _ in pack.stories))
    if missing:
        lines.append("Gaps: " + ", ".join(prep.skill_label(item) for item in missing))
    lines.append(pack.years)
    if pack.people:
        lines.append(referrals.known_reason([person for person, _ in pack.people]))
    return lines
