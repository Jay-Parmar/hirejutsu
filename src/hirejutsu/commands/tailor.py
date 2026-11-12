"""tailor command: a resume and cover note for one job, picked from the bullets in your bank."""

from datetime import datetime
from pathlib import Path

from rich.text import Text

from .. import tailor
from ..applicant import load_applicant
from ..bank import from_resume, load_bank, read_resume, starter_text
from ..resume import load_profile, resume_path
from .report import show_saved
from .track import add_ids, named_jobs


def register(sub) -> None:
    parser = sub.add_parser("tailor", help="write a resume and cover note for a job from your own bullets")
    add_ids(parser, nargs="*")
    parser.add_argument("--init", action="store_true", help="start your bullets in resume.yaml from your resume")
    parser.set_defaults(func=tailor_jobs)


def tailor_jobs(app, args) -> int:
    settings = tailor.load_settings(app.config)
    path = app.config.path(settings["bank"])
    if args.init:
        return start_bank(app, path)
    if not args.ids:
        app.console.print("Give the job to tailor your resume for, like 'hirejutsu tailor 42', "
                          "or start your bullets with 'hirejutsu tailor --init'.")
        return 1
    if not path.exists():
        app.console.print(f"No bullets at {path} yet. Run 'hirejutsu tailor --init' to start them from your resume.")
        return 1
    bank = load_bank(path)
    if not any(entry.bullets for entry in [*bank.work, *bank.projects]):
        app.console.print(f"No bullets in {path} yet. Add yours under work.")
        return 1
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


def start_bank(app, path: Path) -> int:
    """Write the bank from what your resume says. A file that is there already is never written over."""
    if path.exists():
        app.console.print(f"{path} is there already, so it was left as it is.")
        return 1
    bank, left = from_resume(read_resume(resume_path(app.config)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(starter_text(bank, left), encoding="utf-8")
    bullets = sum(len(entry.bullets) for entry in [*bank.work, *bank.projects])
    found = (f"{_count(len(bank.work), 'job')}, {_count(bullets, 'bullet')}, {_count(len(bank.projects), 'project')} "
             f"and {_count(len(bank.education), 'school')}")
    app.console.print(f"Created {path} from your resume: {found}.")
    if left:
        app.console.print(f"It ends with {_count(len(left), 'line')} from your resume that fit no section, "
                          "as comments.")
    app.console.print("Where each line went is a guess, so check the file before you tailor a resume.")
    return 0


def _count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def print_choice(console, resume: tailor.Resume, max_lines: int, path: Path) -> None:
    """The skills of the job the resume shows, the bullets kept under each job and project, and its length."""
    job = resume.job
    console.print(Text(f"{job.title} at {job.company} (id {job.id})", style="bold"))
    asked = list(resume.wanted.skills)
    matched = tailor.matched(resume)
    if asked:
        shown = ", ".join(matched) or "none"
        console.print(Text(f"Skills matched: {shown} ({len(matched)} of the job's {len(asked)})"))
    else:
        console.print("The job names none of the skills hirejutsu knows or your bank lists.")
    missing = [skill for skill in asked if skill not in matched]
    if missing:
        console.print(Text(f"Not on the resume: {', '.join(missing)}"))
    for entry, role in enumerate(resume.roles):
        title = f"{role.title} at {role.company}" if role.company else role.title
        console.print(Text(f"{title}: {_kept(resume, entry)} of {_count(len(role.bullets), 'bullet')}"))
    for entry, project in enumerate(resume.projects, start=len(resume.roles)):
        if _kept(resume, entry):
            kept = f"{_kept(resume, entry)} of {_count(len(project.bullets), 'bullet')}"
            console.print(Text(f"Project {project.name}: {kept}"))
    used = tailor.lines(tailor.blocks(resume))
    if used > max_lines:
        console.print(f"About {used} lines, more than the {max_lines} of one page. "
                      f"Shorten some bullets in {path.name}.")
    else:
        console.print(f"About {used} of {max_lines} lines")


def _kept(resume: tailor.Resume, entry: int) -> int:
    return sum(pick.entry == entry for pick in resume.picks)
