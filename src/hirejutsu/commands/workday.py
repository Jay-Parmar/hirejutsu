"""workday command."""

from pathlib import Path

from rich.markup import escape

from .. import browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..errors import HirejutsuError
from ..fit import fits, resume_texts
from ..models import Job, Profile
from ..resume import load_profile, resume_path
from ..forms import PAUSE, UPLOADS, Report, WindowClosed
from ..workday import STEPS, fill_step, job_page, load_settings, save_fields, steps

# Longest value shown when telling what was filled.
SHOWN = 60


def register(sub) -> None:
    parser = sub.add_parser("workday", help="fill a Workday application in a browser window, you sign in and submit")
    parser.add_argument("link", help="the job's link on its Workday career site")
    parser.add_argument(
        "--dump", action="store_true", help="also save the fields of each step, never their values, to the logs folder"
    )
    parser.add_argument("--resume", metavar="FILE", help="upload this resume, a file in the data folder or a full path")
    parser.set_defaults(func=workday)


def workday(app, args) -> int:
    path = applicant_path(app.config)
    if not path.exists():
        app.console.print(f"No details at {path} yet. Run 'hirejutsu applicant --edit' first.")
        return 1
    details = load_applicant(app.config)
    settings = load_settings(app.config)
    link = args.link if "://" in args.link else f"https://{args.link}"
    chosen = app.config.path(args.resume) if args.resume else None
    skills, resume = from_resume(app, settings["max_skills"], link, chosen)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings) as page:
        page.goto(link)
        return fill_steps(app, page, details, skills, resume, args.dump)


def fill_steps(app, page, details: Applicant, skills: list[str], resume: Path | None, dump: bool) -> int:
    """Fill each step of a Workday application as it shows, until the Review step or until the window closes."""
    app.console.print("Click Apply and sign in yourself. hirejutsu fills each step when it shows.")
    reports: list[Report] = []
    try:
        for step in steps(page):
            if step in STEPS:
                reports.append(fill_step(page, step, details, skills, resume))
                show(app, reports[-1])
                app.console.print("  Check the page, then click Save and Continue yourself.")
            if dump:
                saved = save_fields(page, step, page.url, app.config.logs_dir)
                app.console.print(f"Saved the fields of {escape(step)} to {saved}")
    except WindowClosed:
        app.console.print(f"The window was closed. {summary(reports)}")
        return 0
    app.console.print(f"{summary(reports)} Check the Review step and submit it yourself.")
    app.console.print("hirejutsu stops when you close the window.")
    wait_closed(page)
    return 0


def from_resume(app, max_skills: int, link: str, chosen: Path | None) -> tuple[list[str], Path | None]:
    """The skills to add and the resume to upload, the one you chose or else the best one.

    Without a resume both are left for you.
    """
    if chosen and not chosen.exists():
        raise HirejutsuError(f"Resume not found at {chosen}")
    try:
        profile = load_profile(app.config)
    except HirejutsuError as exc:
        app.console.print(f"{escape(str(exc))} Skills and the resume upload are left for you.")
        return [], None
    resume = chosen or best_resume(app, profile, link)
    if resume.suffix.lower() not in UPLOADS:
        app.console.print(f"Workday takes a PDF or DOCX resume, so {resume.name} is left for you to upload.")
    return profile.skills[:max_skills], resume


def best_resume(app, profile: Profile, link: str) -> Path:
    """The version of your resume that fits the saved job at link best, else your resume."""
    resumes = resume_texts(app.config, profile, strict=False)
    if len(resumes) == 1:
        return resume_path(app.config)
    job = saved_job(app, link)
    if job is None:
        main = resume_path(app.config)
        app.console.print(f"No saved job has this link, so hirejutsu uploads {escape(main.name)}.")
        return main
    best = fits(job, resumes, profile.skills)[0]
    app.console.print(
        f"Uploading {escape(best.path.name)}, the resume that fits {escape(job.title)} at {escape(job.company)} best."
    )
    return best.path


def saved_job(app, link: str) -> Job | None:
    """The saved job at link, if there is one."""
    page = job_page(link)
    return next((job for job in app.store.find_jobs() if job_page(job.url) == page), None)


def show(app, report: Report) -> None:
    """What was filled on a step or form, and what was left."""
    fields = "field" if len(report.filled) == 1 else "fields"
    app.console.print(f"[bold]{escape(report.step)}[/bold]: filled {len(report.filled)} {fields}")
    for label, value in report.filled:
        value = " ".join(value.split())
        shown = value if len(value) <= SHOWN else value[: SHOWN - 3] + "..."
        app.console.print(f"  {escape(label)}: {escape(shown)}")
    if report.left:
        left = [(item.label or "a field without a label") + (" (required)" if item.required else "") for item in report.left]
        app.console.print(f"  Left for you: {escape(', '.join(left))}")


def summary(reports: list[Report]) -> str:
    filled = sum(len(report.filled) for report in reports)
    fields = "field" if filled == 1 else "fields"
    return f"Filled {filled} {fields} on {len(reports)} {'step' if len(reports) == 1 else 'steps'}."


def wait_closed(page) -> None:
    """Wait while you check the application and submit it."""
    try:
        while True:
            page.wait(PAUSE)
    except WindowClosed:
        pass
