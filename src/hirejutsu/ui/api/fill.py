"""Fill: a job's application form in a browser window of its own, filled as hirejutsu fill does, in the background."""

from pathlib import Path

from ... import applications, browser
from ...app import App
from ...applicant import Applicant, applicant_path, load_applicant
from ...commands.fill import letter_text, resume_skills
from ...commands.workday import summary, wait_closed
from ...errors import HirejutsuError
from ...fill import NAMES, assisted, fill_form, form_page, tailored_for, wait_for_form
from ...fit import fits, resume_texts
from ...followups import count
from ...forms import UPLOADS, Report, WindowClosed
from ...models import Job
from ...resume import load_profile, resume_path
from ...workday import STEPS, fill_step, load_settings, steps
from ..routes import ApiError, Request, route
from ..tasks import Task
from .applications import fill_job as fill_prepared, message
from .jobs import find, form_link


@route("POST", "/api/jobs/<int:id>/fill")
def fill_job(request: Request) -> dict:
    """Start filling the job's application form, as hirejutsu fill does. The task ends once you close the window."""
    job = find(request)
    config = request.app.config
    if not applicant_path(config).exists():
        raise ApiError("Add your details for forms first, in Your details")
    details = load_applicant(config)
    settings = load_settings(config)
    link, found = form_link(request.app, job)
    if found is None:
        raise ApiError(f"{link} is not a job on Greenhouse, Lever, Ashby or Workday")
    if applications.target_for(link):
        return fill_prepared(request)
    if not assisted(link, found):
        raise ApiError(message("unsupported_portal"))
    try:
        applications.eligible_job(request.app, job.id)
    except applications.ApplicationBlocked as exc:
        raise ApiError(message(exc.reason)) from exc
    # Without Playwright no window opens, which is better said now than once the task has started.
    browser.playwright()
    system, link = found[0], form_page(link, found[0])
    task = request.server.tasks.start(
        "Fill application", lambda app, task: fill(app, task, job, details, settings, system, link), job.id
    )
    return {"task": task.view()}


def fill(app: App, task: Task, job: Job, details: Applicant, settings: dict, system: str, link: str) -> dict:
    """hirejutsu fill for a saved job, with a line for each step, until you close the window."""
    resume, letter = uploads(app, task, job, details)
    if system == "workday" and letter:
        task.say(f"hirejutsu uploads no cover letter on Workday, so {letter.name} is left for you")
    task.say(f"Opening {link} in {browser.NAMES[settings['browser']]}")
    with browser.open_window(settings, form=system != "workday") as page:
        page.goto(link)
        if system == "workday":
            return fill_steps(task, page, details, resume_skills(app, settings["max_skills"]), resume)
        return fill_page(task, page, system, details, resume, letter)


def fill_page(task: Task, page, system: str, details: Applicant, resume: Path | None, letter: Path | None) -> dict:
    """Fill a one-page form once it shows, then wait while you check and submit it."""
    task.say(f"Waiting for the {NAMES[system]} form. Click Apply if the page asks you to.")
    try:
        wait_for_form(page)
        report = fill_form(page, system, details, resume, letter, letter_text(letter))
    except WindowClosed:
        return {"summary": "The window was closed before the form was filled."}
    say_report(task, report)
    task.say("Check the form, fill in the rest and submit it, then close the window")
    wait_closed(page)
    return {"summary": f"Filled {count(len(report.filled), 'field')} on the {NAMES[system]} form."}


def fill_steps(task: Task, page, details: Applicant, skills: list[str], resume: Path | None) -> dict:
    """Fill each step of a Workday application as it shows, until the Review step, then wait for the window."""
    task.say("Click Apply and sign in yourself. hirejutsu fills each step when it shows.")
    reports: list[Report] = []
    try:
        for step in steps(page):
            if step in STEPS:
                reports.append(fill_step(page, step, details, skills, resume))
                say_report(task, reports[-1])
                task.say("Check the page, then click Save and Continue yourself")
    except WindowClosed:
        return {"summary": f"The window was closed. {summary(reports)}"}
    task.say(f"{summary(reports)} Check the Review step and submit it, then close the window")
    wait_closed(page)
    return {"summary": summary(reports)}


def say_report(task: Task, report: Report) -> None:
    """What was filled on a step or form, and what was left for you."""
    filled = ", ".join(label for label, _ in report.filled)
    task.say(f"{report.step}: filled {count(len(report.filled), 'field')}" + (f": {filled}" if filled else ""))
    if report.left:
        left = [(item.label or "a field without a label") + (" (required)" if item.required else "")
                for item in report.left]
        task.say(f"Left for you: {', '.join(left)}")


def uploads(app: App, task: Task, job: Job, details: Applicant) -> tuple[Path | None, Path | None]:
    """The resume and cover letter to upload, as fill picks them for a saved job, each named in a line.

    What hirejutsu tailor wrote for this job comes first. Without it the resume is the version that fits the job
    best, or else your resume.
    """
    resume, letter = tailored_for(app.config, job, details)
    why = f", tailored for {job.company}"
    if resume is None:
        resume, why = best_resume(app, task, job)
    if resume and resume.suffix.lower() not in UPLOADS:
        task.say(f"Forms take a PDF or DOCX resume, so {resume.name} is left for you to upload")
    elif resume:
        task.say(f"Resume: {resume.name}{why}")
    if letter:
        task.say(f"Cover letter: {letter.name}, tailored for {job.company}")
    return resume, letter


def best_resume(app: App, task: Task, job: Job) -> tuple[Path | None, str]:
    """The version of your resume that fits the job best, or else your resume, and why it is the one."""
    try:
        profile = load_profile(app.config)
    except HirejutsuError as exc:
        task.say(f"{exc} The resume upload is left for you.")
        return None, ""
    resumes = resume_texts(app.config, profile, strict=False)
    if len(resumes) > 1:
        return fits(job, resumes, profile.skills)[0].path, f", the version that fits {job.title} at {job.company} best"
    return resume_path(app.config), ""
