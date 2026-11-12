"""tailor command: a resume and cover note for one job, picked from the bullets in your bank."""

from datetime import datetime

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
        show_saved(app, tailor.save(resume, tailor.cover_note(resume, years), app.config, day), False)
    return 0 if len(jobs) == len(args.ids) else 1
