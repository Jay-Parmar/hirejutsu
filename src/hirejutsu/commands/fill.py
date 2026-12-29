"""fill command: your details in a Greenhouse, Lever, Ashby or Workday application form, in a browser window."""

from pathlib import Path
from urllib.parse import urlparse

from rich.markup import escape

from .. import browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..errors import HirejutsuError
from ..fill import NAMES, OutdatedDocuments, fill_form, form_page, posting, saved_link, tailored_for, wait_for_form
from ..fit import fits, resume_texts
from ..forms import UPLOADS, WindowClosed, dump_fields
from ..models import Job
from ..resume import load_profile, read_text, resume_path
from ..workday import load_settings
from .track import find_job, todays_picks
from .workday import fill_steps, show, wait_closed


def register(sub) -> None:
    parser = sub.add_parser(
        "fill", help="fill a Greenhouse, Lever, Ashby or Workday application in a browser window, you check and submit"
    )
    parser.add_argument(
        "job", metavar="JOB", help="the job's link on Greenhouse, Lever, Ashby or Workday, or the id of a saved job"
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
    settings = load_settings(app.config)
    link, job = named(app, args)
    found = posting(link)
    if found is None:
        raise HirejutsuError(
            f"{link} is not a job on Greenhouse, Lever, Ashby or Workday. "
            "For a Workday site at a company's own address, use 'hirejutsu workday <link>'."
        )
    system = found[0]
    resume, letter = choose_files(app, args, job or saved_job(app, link, found), details)
    if system == "workday" and letter:
        app.console.print(f"hirejutsu uploads no cover letter on Workday, so {escape(letter.name)} is left for you.")
    link = form_page(link, system)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings, form=system != "workday") as page:
        page.goto(link)
        if system == "workday":
            return fill_steps(app, page, details, resume_skills(app, settings["max_skills"]), resume, args.dump)
        return fill_page(app, page, system, details, resume, letter, args.dump)


def named(app, args) -> tuple[str, Job | None]:
    """The link to open, and the saved job when you gave its id or its number in today's picks."""
    if args.job.isdigit():
        job = find_job(app.store, int(args.job), todays_picks(app.store) if args.today else None)
        return saved_link(app.config, job), job
    if args.today:
        raise HirejutsuError("With -t, give the number of one of today's picks, like 'hirejutsu fill -t 3'.")
    return (args.job if "://" in args.job else f"https://{args.job}"), None


def saved_job(app, link: str, found: tuple[str, str]) -> Job | None:
    """Match the posting and actual form destination before using a saved job's documents."""
    system = found[0]
    expected = urlparse(form_page(link, system))
    matches = []
    for job in app.store.find_jobs():
        if posting(job.url) != found and (job.source, job.external_id) != found:
            continue
        stored = saved_link(app.config, job)
        target = urlparse(form_page(stored, system))
        if (
            posting(stored) == found
            and (target.scheme, target.netloc.lower()) == (expected.scheme, expected.netloc.lower())
            and (system == "workday" or target.path.rstrip("/") == expected.path.rstrip("/"))
        ):
            matches.append(job)
    return matches[0] if len(matches) == 1 else None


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


def resume_skills(app, most: int) -> list[str]:
    """The first skills of your resume, to add to a Workday form. None when the resume cannot be read."""
    try:
        return load_profile(app.config).skills[:most]
    except HirejutsuError:
        return []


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
