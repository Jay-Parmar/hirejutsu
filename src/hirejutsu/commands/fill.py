"""fill command: your details in a Greenhouse, Lever or Ashby application form, in a browser window."""

from pathlib import Path

from rich.markup import escape

from .. import browser
from ..applicant import Applicant, applicant_path, load_applicant
from ..errors import HirejutsuError
from ..fill import NAMES, fill_form, form_page, posting, tailored, wait_for_form
from ..fit import fits, resume_texts
from ..forms import UPLOADS, WindowClosed
from ..models import Job
from ..resume import load_profile, read_text, resume_path
from ..workday import load_settings
from .workday import show, wait_closed

# The systems that ask for the whole application on one page.
ONE_PAGE = ("greenhouse", "lever", "ashby")


def register(sub) -> None:
    parser = sub.add_parser(
        "fill", help="fill a Greenhouse, Lever or Ashby application in a browser window, you check and submit"
    )
    parser.add_argument("job", metavar="LINK", help="the job's link on Greenhouse, Lever or Ashby")
    parser.set_defaults(func=fill)


def fill(app, args) -> int:
    path = applicant_path(app.config)
    if not path.exists():
        app.console.print(f"No details at {path} yet. Run 'hirejutsu applicant --edit' first.")
        return 1
    details = load_applicant(app.config)
    settings = load_settings(app.config)
    link = args.job if "://" in args.job else f"https://{args.job}"
    found = posting(link)
    if found is None or found[0] not in ONE_PAGE:
        raise HirejutsuError(
            "This link is not a job on Greenhouse, Lever or Ashby. For a Workday form, use 'hirejutsu workday <link>'."
        )
    system = found[0]
    resume, letter = choose_files(app, details, saved_job(app, found))
    link = form_page(link, system)
    app.console.print(f"Opening {escape(link)} in {browser.NAMES[settings['browser']]}.")
    with browser.open_window(settings, form=True) as page:
        page.goto(link)
        return fill_page(app, page, system, details, resume, letter)


def saved_job(app, found: tuple[str, str]) -> Job | None:
    """The saved job that a link opens, if there is one. found is what posting says of the link."""
    jobs = app.store.find_jobs()
    return next((job for job in jobs if found in (posting(job.url), (job.source, job.external_id))), None)


def choose_files(app, details: Applicant, job: Job | None) -> tuple[Path | None, Path | None]:
    """The resume and cover letter to upload, and says which ones.

    What hirejutsu tailor wrote for the company of the saved job comes first.
    """
    resume, letter = tailored(app.config, details, job.company) if job else (None, None)
    if resume:
        app.console.print(f"Resume: {escape(resume.name)}, tailored for {escape(job.company)}")
    if letter:
        app.console.print(f"Cover letter: {escape(letter.name)}, tailored for {escape(job.company)}")
    return resume or choose_resume(app, job), letter


def choose_resume(app, job: Job | None) -> Path | None:
    """The resume to upload: the version that fits the saved job best, or else your resume. Says which one."""
    try:
        profile = load_profile(app.config)
    except HirejutsuError as exc:
        app.console.print(f"{escape(str(exc))} The resume upload is left for you.")
        return None
    resume, why = resume_path(app.config), ""
    resumes = resume_texts(app.config, profile, strict=False)
    if job and len(resumes) > 1:
        resume = fits(job, resumes, profile.skills)[0].path
        why = f", the version that fits {job.title} at {job.company} best"
    if resume.suffix.lower() in UPLOADS:
        app.console.print(f"Resume: {escape(resume.name + why)}")
    else:
        app.console.print(f"Forms take a PDF or DOCX resume, so {escape(resume.name)} is left for you to upload.")
    return resume


def letter_text(letter: Path | None) -> str:
    """A cover letter as text, for a form that takes it in a box for text. The note tailor wrote has a copy as text."""
    if letter is None:
        return ""
    copy = letter.with_suffix(".txt")
    try:
        return copy.read_text(encoding="utf-8").strip() if copy.exists() else read_text(letter).strip()
    except HirejutsuError:
        return ""


def fill_page(app, page, system: str, details: Applicant, resume: Path | None, letter: Path | None) -> int:
    """Fill a one-page form once it shows, then wait while you check and submit it."""
    app.console.print(f"hirejutsu fills the {NAMES[system]} form when it shows. Click Apply if the page asks you to.")
    try:
        wait_for_form(page)
        report = fill_form(page, system, details, resume, letter, letter_text(letter))
    except WindowClosed:
        app.console.print("The window was closed before the form showed, so nothing was filled.")
        return 0
    show(app, report)
    app.console.print("  Check the form, fill in the rest and submit it yourself.")
    app.console.print("hirejutsu stops when you close the window.")
    wait_closed(page)
    return 0
