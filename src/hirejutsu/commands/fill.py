"""Fill a selected hosted application for review."""

from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from rich.markup import escape

from .. import applications, browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..destinations import manual_destination
from ..errors import HirejutsuError
from ..fill import (
    NAMES, OutdatedDocuments, assisted, fill_form, form_page, posting, saved_link, tailored_for, wait_for_form,
)
from ..fit import fits, resume_texts
from ..forms import UPLOADS, WindowClosed, dump_fields
from ..form_fixture import load_pin
from ..models import Job
from ..resume import load_profile, read_text, resume_path
from .track import find_job, todays_picks
from .workday import checked_link, fill_steps, resume_skills, saved_workday_job, show, wait_closed


def register(sub) -> None:
    parser = sub.add_parser(
        "fill", help="fill a supported application in a browser window, you check and submit"
    )
    parser.add_argument(
        "job", metavar="JOB", help="a supported posting link or the id of a saved job"
    )
    parser.add_argument("-t", "--today", action="store_true", help="JOB is a number in today's picks (the # column)")
    parser.add_argument(
        "--dump", action="store_true", help="also save the fields of the form, never their values, to the logs folder"
    )
    parser.add_argument("--resume", metavar="FILE", help="upload this resume, a file in the data folder or a full path")
    parser.add_argument(
        "--cover-letter", metavar="FILE", help="upload this cover letter, a file in the data folder or a full path"
    )
    parser.set_defaults(func=fill)


def fill(app, args) -> int:
    path = applicant_path(app.config)
    if not path.exists():
        app.console.print(f"No details at {path} yet. Run 'hirejutsu applicant --edit' first.")
        return 1
    details = load_applicant(app.config)
    settings = applications.browser_settings(app)
    link, job = named(app, args)
    link = checked_link(link)
    found = posting(link)
    if found and found[0] == "workday":
        saved = saved_workday_job(app, link)
        if job and saved and job.id != saved.id:
            raise HirejutsuError("This Workday link belongs to another saved job.")
        job = job or saved
    else:
        job = job or saved_job(app, link, found)
    target = applications.form_target(app, link)
    try:
        if job:
            applications.eligible_job(app, job.id)
            saved = applications.job_target(app, job)
            if target and target != saved:
                raise applications.ApplicationBlocked("plan_changed")
            target = saved
        if target:
            return fill_hosted(app, args, job, details, settings, target)
        if manual_destination(link):
            raise HirejutsuError("Complete this application manually. Check the board in config.yaml under playbooks.")
        if found is None:
            raise HirejutsuError(
                f"{link} is not a job on Greenhouse, Lever, Ashby or Workday. "
                "For a Workday site at a company's own address, use 'hirejutsu workday <link>'."
            )
        if not assisted(link, found):
            raise HirejutsuError("Cannot verify this posting. Open its employer page to check the link.")
    except applications.ApplicationBlocked as exc:
        raise HirejutsuError(f"Cannot fill this application: {exc.reason.replace('_', ' ')}.") from exc
    except OSError as exc:
        raise HirejutsuError("Check the application folder and selected files before filling.") from exc
    system = found[0]
    resume, letter = choose_files(app, args, job, details)
    if system == "workday" and letter:
        app.console.print(f"hirejutsu uploads no cover letter on Workday, so {escape(letter.name)} is left for you.")
    link = form_page(link, system)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings, form=system != "workday") as page:
        page.goto(link)
        if system == "workday":
            skills = resume_skills(app, settings["max_skills"], resume, auto_selected=not args.resume)
            return fill_steps(app, page, details, skills, resume, args.dump, expected_link=link)
        return fill_page(app, page, system, details, resume, letter, args.dump)


def fill_hosted(app, args, job: Job | None, details: Applicant, settings: dict, target: tuple[str, str]) -> int:
    """Use the same verified runner for saved jobs, pasted links and explicit attachments."""
    portal, url = target
    folder = app.config.logs_dir if args.dump else None
    outcome = {}

    def review(result: dict) -> None:
        outcome.update(result)
        app.console.print(f"{NAMES[portal]}: {result['reason'].replace('_', ' ')}.")
        if result["status"] in ("needs_input", "ready_for_review"):
            if folder:
                app.console.print(f"Saved the fields of the form in {escape(str(folder))}")
            app.console.print("Check the form, fill in the rest and submit it yourself.")
        elif result["reason"] == "identity_mismatch":
            app.console.print("Check the account in your browser before trying again.")

    if job and not args.resume and not args.cover_letter:
        record = app.store.application(job.id) or applications.prepare(app, job.id)
        if (record["plan"]["portal"], record["plan"]["url"]) != target:
            raise applications.ApplicationBlocked("plan_changed")
        applications.execute(app, job.id, review, dump_folder=folder)
    else:
        with applications.runner_lock(app.home), TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            app.store.recover_applications()
            if job:
                job = applications.eligible_job(app, job.id)
                load_pin(settings, app.home, job.id)
                if applications.job_target(app, job) != target:
                    raise applications.ApplicationBlocked("plan_changed")
            elif app.store.application_conflict(0, url):
                raise applications.ApplicationBlocked("duplicate_application")
            if details != load_applicant(app.config):
                raise applications.ApplicationBlocked("plan_changed")
            applications.check_identity(portal, details)
            resume, letter = choose_files(app, args, job, details)
            if not resume or resume.suffix.lower() not in UPLOADS:
                raise applications.ApplicationBlocked("no_uploadable_resume")
            try:
                resume = applications.stage_file(Path(temp) / "resume", applications.attachment(resume))
                if letter:
                    letter = applications.stage_file(Path(temp) / "cover-letter", applications.attachment(letter))
            except OSError as exc:
                raise applications.ApplicationBlocked("attachment_unavailable") from exc
            if folder:
                settings["dump_folder"] = folder
            applications.PORTALS[portal].run(settings, url, details, resume, letter, review)
    return int(outcome.get("status") not in ("needs_input", "ready_for_review"))


def named(app, args) -> tuple[str, Job | None]:
    """The link to open, and the saved job when you gave its id or its number in today's picks."""
    if args.job.isdigit():
        job = find_job(app.store, int(args.job), todays_picks(app.store) if args.today else None)
        return saved_link(app.config, job), job
    if args.today:
        raise HirejutsuError("With -t, give the number of one of today's picks, like 'hirejutsu fill -t 3'.")
    return (args.job if "://" in args.job else f"https://{args.job}"), None


def saved_job(app, link: str, found: tuple[str, str] | None) -> Job | None:
    """Match the posting and actual form destination before using a saved job's documents."""
    destination = applications.form_target(app, link)
    if not destination and found and not assisted(link, found):
        return None
    expected = urlparse(link)
    matches = []
    for job in app.store.find_jobs():
        if destination:
            # A tracking parameter must never hide an already reviewed hosted posting.
            stored = applications.form_target(app, job.url)
            if (not stored and job.source == destination[0] == "greenhouse"
                    and job.external_id == destination[1].rsplit("/", 1)[-1]):
                stored = applications.job_target(app, job)
            if stored == destination:
                matches.append(job)
            continue
        target = urlparse(job.url)
        if (target.scheme, target.netloc.lower()) != (expected.scheme, expected.netloc.lower()):
            continue
        if found and found[0] == "workday":
            if posting(job.url) == found:
                matches.append(job)
            continue
        if target.path.rstrip("/") != expected.path.rstrip("/") or target.params != expected.params:
            continue
        if found and posting(job.url) == found:
            matches.append(job)
            continue
        # Some companies use a numeric path with or without a gh_jid query parameter.
        number = expected.path.rstrip("/").rsplit("/", 1)[-1]
        if (job.source == "greenhouse" and number == job.external_id and number.isdigit()
                and (not found or found == ("greenhouse", number)) and applications.job_target(app, job)):
            matches.append(job)
    if len(matches) > 1:
        raise HirejutsuError("Several saved jobs point to this form. Use the saved job ID.")
    return matches[0] if matches else None


def choose_files(app, args, job: Job | None, details: Applicant) -> tuple[Path | None, Path | None]:
    """The resume and cover letter to upload, and says which ones.

    A file you chose comes first, then what hirejutsu tailor wrote for the saved job. Otherwise the resume
    is the version that fits the job best, or else your resume.
    """
    resume, why = chosen(app, args.resume, "Resume"), ""
    letter, note = chosen(app, args.cover_letter, "Cover letter"), ""
    try:
        written = tailored_for(app.config, job, details) if job else (None, None)
    except OutdatedDocuments:
        if not resume:
            raise
        written = (None, None)
    if not resume and written[0]:
        resume, why = written[0], f", tailored for {job.company}"
    if not resume:
        resume, why = best_resume(app, job)
    if not letter and written[1]:
        letter, note = written[1], f", tailored for {job.company}"
    if resume and resume.suffix.lower() not in UPLOADS:
        app.console.print(f"Forms take a PDF or DOCX resume, so {escape(resume.name)} is left for you to upload.")
    elif resume:
        app.console.print(f"Resume: {escape(resume.name + why)}")
    if letter:
        app.console.print(f"Cover letter: {escape(letter.name + note)}")
    return resume, letter


def chosen(app, name: str | None, what: str) -> Path | None:
    """The file you chose with an option, in the data folder or at a full path. It has to be there."""
    path = app.config.path(name) if name else None
    if path and not path.exists():
        raise HirejutsuError(f"{what} not found at {path}")
    return path


def best_resume(app, job: Job | None) -> tuple[Path | None, str]:
    """The version of your resume that fits the saved job best, or else your resume, and why it is the one."""
    try:
        profile = load_profile(app.config)
    except HirejutsuError as exc:
        app.console.print(f"{escape(str(exc))} The resume upload is left for you.")
        return None, ""
    resumes = resume_texts(app.config, profile, strict=False)
    if job and len(resumes) > 1:
        return fits(job, resumes, profile.skills)[0].path, f", the version that fits {job.title} at {job.company} best"
    return resume_path(app.config), ""


def letter_text(letter: Path | None) -> str:
    """Read the selected letter for forms that accept text."""
    if letter is None:
        return ""
    try:
        return read_text(letter).strip()
    except HirejutsuError:
        return ""


def fill_page(
    app, page, system: str, details: Applicant, resume: Path | None, letter: Path | None, dump: bool,
) -> int:
    """Fill a one-page form once it shows, then wait while you check and submit it."""
    app.console.print(f"hirejutsu fills the {NAMES[system]} form when it shows. Click Apply if the page asks you to.")
    try:
        wait_for_form(page)
        report = fill_form(page, system, details, resume, letter, letter_text(letter))
        saved = dump_fields(page, system, "form", page.url, app.config.logs_dir) if dump else None
    except WindowClosed:
        app.console.print("The window was closed before the form was filled.")
        return 0
    show(app, report)
    app.console.print("  Check the form, fill in the rest and submit it yourself.")
    if saved:
        app.console.print(f"Saved the fields of the form to {saved}")
    app.console.print("hirejutsu stops when you close the window.")
    wait_closed(page)
    return 0
