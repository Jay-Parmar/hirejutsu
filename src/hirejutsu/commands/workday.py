"""workday command."""

from pathlib import Path
from urllib.parse import urlsplit

from rich.markup import escape

from .. import applications, browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..config import Config
from ..errors import HirejutsuError
from ..fit import fits, resume_texts
from ..models import Job, Profile
from ..resume import load_profile, resume_path
from ..forms import PAUSE, UPLOADS, Report, WindowClosed
from ..store import APPLIED
from ..workday import STEPS, fill_step, hosted_job_link, job_identity, job_page, load_settings, save_fields, steps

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


def saved_workday_job(app, link: str) -> Job | None:
    """Find this requisition across hosted URLs, even if an earlier receipt used a different link."""
    key = job_identity(link)
    if not key:
        raise HirejutsuError("Use a full HTTPS job link from a Workday career site.")
    ids = {job_id for job_id, url in app.store.workday_links() if job_identity(url) == key}
    if not ids:
        return None
    matches = [app.store.get_job(job_id) for job_id in sorted(ids)]
    for job in matches:
        if job.status in APPLIED or any(status in APPLIED for status, _, _ in app.store.history(job.id)):
            raise HirejutsuError(f"Already applied to this Workday posting. Check job {job.id}.")
    if len(matches) != 1:
        raise HirejutsuError("Several saved jobs match this Workday posting. Review the duplicates first.")
    return matches[0]


def checked_link(link: str) -> str:
    """Normalize hosted links and reject malformed addresses before logging or opening them."""
    try:
        url = urlsplit(link)
        host = url.hostname
    except ValueError:
        host = None
    if (not host or url.scheme != "https" or url.netloc.lower() != host
            or not link.isprintable() or any(ch.isspace() or ch == "\\" for ch in link)):
        raise HirejutsuError("Use an HTTPS job link without credentials or a custom port.")
    if {"myworkdayjobs", "myworkdaysite"}.intersection(host.split(".")):
        clean = hosted_job_link(link)
        if not clean:
            raise HirejutsuError("Use the Workday job posting link instead of the company or login page.")
        return clean
    return link


def workday(app, args) -> int:
    path = applicant_path(app.config)
    if not path.exists():
        app.console.print(f"No details at {path} yet. Run 'hirejutsu applicant --edit' first.")
        return 1
    details = load_applicant(app.config)
    settings = load_settings(app.config)
    link = checked_link(args.link if "://" in args.link else f"https://{args.link}")
    hosted = hosted_job_link(link)
    if hosted:
        if job := saved_workday_job(app, link):
            try:
                applications.eligible_job(app, job.id)
            except applications.ApplicationBlocked as exc:
                raise HirejutsuError(f"Cannot fill this application: {exc.reason.replace('_', ' ')}.") from exc
    chosen = app.config.path(args.resume) if args.resume else None
    skills, resume = from_resume(app, settings["max_skills"], link, chosen)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings) as page:
        page.goto(link)
        return fill_steps(app, page, details, skills, resume, args.dump, expected_link=hosted or None)


def fill_steps(app, page, details: Applicant, skills: list[str], resume: Path | None, dump: bool,
               *, expected_link: str | None = None) -> int:
    """Fill each step of a Workday application as it shows, until the Review step or until the window closes."""
    app.console.print("Click Apply and sign in yourself. hirejutsu fills each step when it shows.")
    reports: list[Report] = []
    try:
        for step in steps(page, expected_link=expected_link):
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
    if chosen and not chosen.is_file():
        raise HirejutsuError(f"Resume not found at {chosen}")
    if chosen:
        resume = chosen
        skills = resume_skills(app, max_skills, resume)
    else:
        try:
            profile = load_profile(app.config)
        except HirejutsuError as exc:
            app.console.print(f"{escape(str(exc))} Skills and the resume upload are left for you.")
            return [], None
        resume = best_resume(app, profile, link)
        skills = (profile.skills[:max_skills] if resume == resume_path(app.config)
                  else resume_skills(app, max_skills, resume, auto_selected=True))
    if resume.suffix.lower() not in UPLOADS:
        app.console.print(f"Workday takes a PDF or DOCX resume, so {escape(resume.name)} is left for you to upload.")
    return skills, resume


def resume_skills(app, most: int, resume: Path | None, *, auto_selected: bool = False) -> list[str]:
    """Prefer the attachment. A shortened automatic variant can omit the skills section."""
    if not resume:
        return []
    config = Config({**app.config.data, "resume": str(resume)}, app.config.home)
    try:
        skills = load_profile(config).skills
        if auto_selected and not skills and resume != resume_path(app.config):
            skills = load_profile(app.config).skills
        return skills[:most]
    except (HirejutsuError, OSError):
        return []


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
    if hosted_job_link(link):
        return saved_workday_job(app, link)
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
