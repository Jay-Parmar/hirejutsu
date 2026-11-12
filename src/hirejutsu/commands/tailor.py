"""tailor command: a resume and cover note for one job, picked from the bullets in your bank."""

from datetime import datetime
from pathlib import Path

from rich.text import Text

from .. import tailor
from ..applicant import load_applicant
from ..bank import load_bank
from ..resume import load_profile
from .report import show_saved
from .track import add_ids, named_jobs


def register(sub) -> None:
    parser = sub.add_parser("tailor", help="write a resume and cover note for a job from your own bullets")
    add_ids(parser, nargs="*")
    parser.set_defaults(func=tailor_jobs)


def tailor_jobs(app, args) -> int:
    settings = tailor.load_settings(app.config)
    path = app.config.path(settings["bank"])
    if not args.ids:
        app.console.print("Give the job to tailor your resume for, like 'hirejutsu tailor 42'.")
        return 1
    if not path.exists():
        app.console.print(f"No bullets at {path} yet.")
        return 1
    bank = load_bank(path)
    applicant = load_applicant(app.config)
    if not applicant.name:
        app.console.print("Your name is missing from the resume. Run 'hirejutsu applicant --edit' to add it.")
    years = load_profile(app.config).years
    day = datetime.now().astimezone().date()
    jobs = named_jobs(app, args)
    for job in jobs:
        resume = tailor.resume_for(job, bank, applicant, settings["max_lines"])
        print_choice(app.console, resume, settings["max_lines"], path)
        show_saved(app, tailor.save(resume, tailor.cover_note(resume, years), app.config, day), False)
    return 0 if len(jobs) == len(args.ids) else 1


def print_choice(console, resume: tailor.Resume, max_lines: int, path: Path) -> None:
    """The skills of the job the resume shows, the bullets kept under each job and project, and its length."""
    job = resume.job
    console.print(Text(f"{job.title} at {job.company} (id {job.id})", style="bold"))
    asked = list(resume.wanted.skills)
    matched = tailor.matched(resume)
    console.print(Text(f"Skills matched: {', '.join(matched) or 'none'} ({len(matched)} of the job's {len(asked)})"))
    missing = [skill for skill in asked if skill not in matched]
    if missing:
        console.print(Text(f"Not on the resume: {', '.join(missing)}"))
    for entry, role in enumerate(resume.roles):
        title = f"{role.title} at {role.company}" if role.company else role.title
        console.print(Text(f"{title}: {_kept(resume, entry)} of {len(role.bullets)} bullets"))
    for entry, project in enumerate(resume.projects, start=len(resume.roles)):
        if _kept(resume, entry):
            console.print(Text(f"Project {project.name}: {_kept(resume, entry)} of {len(project.bullets)} bullets"))
    used = tailor.lines(tailor.blocks(resume))
    if used > max_lines:
        console.print(f"About {used} lines, more than the {max_lines} of one page. "
                      f"Shorten some bullets in {path.name}.")
    else:
        console.print(f"About {used} of {max_lines} lines")


def _kept(resume: tailor.Resume, entry: int) -> int:
    return sum(pick.entry == entry for pick in resume.picks)
