"""Tailor: a resume and cover note for one job, from the bullets in your bank, as hirejutsu tailor writes them."""

from datetime import datetime
from pathlib import Path

from ... import tailor
from ...applicant import load_applicant
from ...bank import load_bank
from ...followups import count
from ...resume import load_profile
from ..routes import ApiError, Request, route
from .files import written
from .jobs import find


@route("POST", "/api/jobs/<int:id>/tailor")
def tailor_job(request: Request) -> dict:
    """Write a resume and cover note for the job, as hirejutsu tailor does. Without a bank the answer names it."""
    job = find(request)
    config = request.app.config
    settings = tailor.load_settings(config)
    path = config.path(settings["bank"])
    if not path.exists():
        return {"missing": str(path)}
    bank = load_bank(path)
    if not any(entry.bullets for entry in [*bank.work, *bank.projects]):
        raise ApiError(f"No bullets in {path} yet. Add yours under work.")
    applicant = load_applicant(config)
    years = load_profile(config).years
    resume = tailor.resume_for(job, bank, applicant, settings["max_lines"])
    day = datetime.now().astimezone().date()
    paths = tailor.save(resume, tailor.cover_note(resume, years), config, day)
    unnamed = [] if applicant.name else ["Your name is missing from your details, so the resume has none."]
    return {"lines": unnamed + choice(resume, settings["max_lines"], path), "files": written(request, paths),
            "folder": str(paths[0].parent)}


def choice(resume: tailor.Resume, max_lines: int, bank: Path) -> list[str]:
    """What tailor says it chose: the job's skills the resume shows and doesn't, the bullets kept and the length."""
    asked = list(resume.wanted.skills)
    matched = tailor.matched(resume)
    if asked:
        lines = [f"Skills matched: {', '.join(matched) or 'none'} ({len(matched)} of the job's {len(asked)})"]
    else:
        lines = ["The job names none of the skills hirejutsu knows or your bank lists."]
    missing = [skill for skill in asked if skill not in matched]
    if missing:
        lines.append(f"Not on the resume: {', '.join(missing)}")
    for entry, role in enumerate(resume.roles):
        title = f"{role.title} at {role.company}" if role.company else role.title
        lines.append(f"{title}: {kept(resume, entry)} of {count(len(role.bullets), 'bullet')}")
    for entry, project in enumerate(resume.projects, start=len(resume.roles)):
        if kept(resume, entry):
            lines.append(f"Project {project.name}: {kept(resume, entry)} of {count(len(project.bullets), 'bullet')}")
    used = tailor.lines(tailor.blocks(resume))
    if used > max_lines:
        lines.append(f"About {used} lines, more than the {max_lines} of one page. Shorten some bullets in {bank.name}.")
    else:
        lines.append(f"About {used} of {max_lines} lines")
    return lines


def kept(resume: tailor.Resume, entry: int) -> int:
    """How many bullets of a job or project the resume kept."""
    return sum(pick.entry == entry for pick in resume.picks)
