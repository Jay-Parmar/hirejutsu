"""Fill: a job's application form in a browser window of its own, filled as hirejutsu fill does, in the background."""

from pathlib import Path

from ... import applications, browser
from ...app import App
from ...applicant import Applicant, applicant_path, load_applicant
from ...commands.fill import letter_text
from ...commands.workday import resume_skills, saved_workday_job, summary, wait_closed
from ...errors import HirejutsuError
from ...fill import NAMES, assisted, fill_form, form_page, tailored_for, wait_for_form
from ...fit import fits, resume_texts
from ...followups import count
from ...forms import UPLOADS, Report, WindowClosed
from ...models import Job
from ...resume import load_profile, resume_path
from ...workday import STEPS, fill_step, hosted_job_link, load_settings, steps
from ..routes import ApiError, Request, route
from ..tasks import Task
from .applications import fill_job as fill_prepared, message
from .jobs import find, form_link, workday_revision


@route("POST", "/api/applications/workday/fill")
def fill_workday(request: Request) -> dict:
    """Fill a pasted posting without adding a job or marking it as applied."""
    link = hosted_job_link(request.text("url"))
    if not link:
        raise ApiError("Paste the public HTTPS link to an individual Workday job.")
    return start_assisted(request, None, "workday", link)


@route("POST", "/api/jobs/<int:id>/fill")
def fill_job(request: Request) -> dict:
    """Start filling the job's application form, as hirejutsu fill does. The task ends once you close the window."""
    job = find(request)
    link, found = form_link(request.app, job)
    if "workday_revision" in request.body:
        if not found or found[0] != "workday" or request.text("workday_revision") != workday_revision(job):
            raise ApiError("This Workday job changed. Reopen the posting before filling it.")
    if applications.job_target(request.app, job):
        return fill_prepared(request)
    if found is None:
        if job.source == "workday":
            raise ApiError("Check the public link to this Workday job.")
        raise ApiError(f"{link} is not a job on Greenhouse, Lever, Ashby or Workday")
    if not assisted(link, found):
        raise ApiError(message("unsupported_portal"))
    return start_assisted(request, job, found[0], form_page(link, found[0]))


def start_assisted(request: Request, job: Job | None, system: str, link: str) -> dict:
    if system == "workday":
        # A paste and a saved job button must observe the same history across posting aliases.
        saved = saved_workday_job(request.app, link)
        if job and (not saved or workday_revision(saved) != workday_revision(job)):
            raise ApiError("This Workday job changed. Reopen the posting before filling it.")
        job = saved
    if job:
        try:
            applications.eligible_job(request.app, job.id)
        except applications.ApplicationBlocked as exc:
            raise ApiError(message(exc.reason)) from exc
    config = request.app.config
    if not applicant_path(config).exists():
        raise ApiError("Add your details for forms first, in Your details")
    details = load_applicant(config)
    settings = load_settings(config)
    # Without Playwright no window opens, which is better said now than once the task has started.
    browser.playwright()
    task = request.server.tasks.start(
        "Fill application", lambda app, task: fill(app, task, job, details, settings, system, link),
        job.id if job else None,
    )
    return {"task": task.view()}


def fill(app: App, task: Task, job: Job | None, details: Applicant, settings: dict, system: str, link: str) -> dict:
    """Report each step until the user closes the window."""
    resume, letter = uploads(app, task, job, details)
    if system == "workday" and letter:
        task.say(f"hirejutsu uploads no cover letter on Workday, so {letter.name} is left for you")
    task.say(f"Opening {link} in {browser.NAMES[settings['browser']]}")
    with browser.open_window(settings, form=system != "workday") as page:
        page.goto(link)
        if system == "workday":
            skills = resume_skills(app, settings["max_skills"], resume, auto_selected=True)
            return fill_steps(task, page, details, skills, resume, link, job)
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


def fill_steps(task: Task, page, details: Applicant, skills: list[str], resume: Path | None, link: str,
               job: Job | None = None) -> dict:
    """Fill each step of a Workday application as it shows, until the Review step, then wait for the window."""
    task.say("Click Apply and sign in yourself. hirejutsu fills each step when it shows.")
    reports: list[Report] = []
    try:
        for step in steps(page, expected_link=link):
            if step in STEPS:
                reports.append(fill_step(page, step, details, skills, resume))
                say_report(task, reports[-1])
                task.say("Check the page, then click Save and Continue yourself")
    except WindowClosed:
        return {"summary": f"The window was closed. {summary(reports)}"}
    task.say(f"{summary(reports)} Check the Review step and submit it, then close the window")
    wait_closed(page)
    result = {"summary": summary(reports)}
    if job:
        result["workday_revision"] = workday_revision(job)
    return result


def say_report(task: Task, report: Report) -> None:
    """What was filled on a step or form, and what was left for you."""
    filled = ", ".join(label for label, _ in report.filled)
    task.say(f"{report.step}: filled {count(len(report.filled), 'field')}" + (f": {filled}" if filled else ""))
    if report.left:
        left = [(item.label or "a field without a label") + (" (required)" if item.required else "")
                for item in report.left]
        task.say(f"Left for you: {', '.join(left)}")


def uploads(app: App, task: Task, job: Job | None, details: Applicant) -> tuple[Path | None, Path | None]:
    """The resume and cover letter to upload, as fill picks them for a saved job, each named in a line.

    What hirejutsu tailor wrote for this job comes first. Without it the resume is the version that fits the job
    best, or else your resume.
    """
    resume, letter = tailored_for(app.config, job, details) if job else (None, None)
    why = f", tailored for {job.company}" if job else ""
    if resume is None:
        resume, why = best_resume(app, task, job)
    if resume and resume.suffix.lower() not in UPLOADS:
        task.say(f"Forms take a PDF or DOCX resume, so {resume.name} is left for you to upload")
    elif resume:
        task.say(f"Resume: {resume.name}{why}")
    if letter:
        task.say(f"Cover letter: {letter.name}, tailored for {job.company}")
    return resume, letter


def best_resume(app: App, task: Task, job: Job | None) -> tuple[Path | None, str]:
    """The version of your resume that fits the job best, or else your resume, and why it is the one."""
    try:
        profile = load_profile(app.config)
    except HirejutsuError as exc:
        task.say(f"{exc} The resume upload is left for you.")
        return None, ""
    if job is None:
        return resume_path(app.config), ""
    resumes = resume_texts(app.config, profile, strict=False)
    if len(resumes) > 1:
        return fits(job, resumes, profile.skills)[0].path, f", the version that fits {job.title} at {job.company} best"
    return resume_path(app.config), ""
