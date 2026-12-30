"""prep command: an interview prep pack for a job, from what hirejutsu knows about it and you."""

from datetime import datetime
from hashlib import sha256
from pathlib import Path

from rich.text import Text

from .. import interviews, practice, prep, referrals
from ..applicant import load_applicant
from ..bank import Bank, load_bank
from ..companies import load_companies
from ..config import Config
from ..direct import careers_board, careers_page
from ..errors import HirejutsuError
from ..fit import Fit, fits, job_skills, resume_texts
from ..models import Job, Profile
from ..resume import load_profile, read_version
from ..tailor import FOLDER, bank_path
from .fit import years_line
from .report import show_saved
from .track import add_ids, find_job, todays_picks


def register(sub) -> None:
    parser = sub.add_parser("prep", help="write an interview prep pack for a job")
    add_ids(parser, nargs=1)
    parser.add_argument("--open", action="store_true", help="open the HTML page in your browser")
    parser.set_defaults(func=prepare)


def prepare(app, args) -> int:
    job = find_job(app.store, args.ids[0], todays_picks(app.store) if args.today else None)
    pack = build_pack(app, job)
    print_pack(app.console, pack)
    show_saved(app, prep.save_pages(pack, app.config, datetime.now().astimezone().date()), args.open)
    return 0


def after_interview(app, job: Job) -> None:
    """Write the pack for a job that just got an interview, unless prep.auto is off.

    A problem, like a resume that can't be read or a file that can't be saved, is only reported, as the status
    is set already.
    """
    try:
        if app.config.section("prep", prep.PREP_DEFAULTS)["auto"]:
            day = datetime.now().astimezone().date()
            show_saved(app, prep.save_pages(build_pack(app, job), app.config, day), False)
    except (HirejutsuError, OSError) as exc:
        app.console.print(Text(f"No prep pack for job {job.id}: {exc}"))


def build_pack(app, job: Job) -> prep.Pack:
    """The pack for a job, from your resume and bullets, the job's history and the people you know."""
    config = app.config
    profile = load_profile(config)
    resumes = resume_texts(config, profile)
    history = app.store.history(job.id)
    applied = prep.applied_on(history)
    best, files, basis = match_resume(app, job, applied, profile, resumes)
    folder = config.home / FOLDER
    resume = files["resume"]["name"] if files else prep.sent_resume(folder, job, applied, best, len(resumes) > 1)
    checklist = prep.checklist(job, resume, list(load_applicant(config).links.values()), estimate=not files)
    if basis == "fallback":
        checklist.append(f"The confirmed resume is missing or changed. Prep uses {best.path.name} for examples.")
    if letter := files.get("cover_letter"):
        checklist.append(f"Review the submitted cover letter {letter['name']}")
    asked = job_skills(job, profile.skills)
    path = bank_path(config)
    found = prep.evidence(job, asked, best, load_bank(path) if path.exists() else Bank())
    jobs = prep.company_jobs(app.store, job)
    people = referrals.load_network(config).at(job.company)
    return prep.Pack(
        job, history, found, prep.stories(found), prep.topics(job, asked), years_line(job, profile.years),
        prep.applications(jobs, job), prep.known_people(jobs, people, job), prep.recruiter_emails(jobs, job),
        careers(config, job), prep.questions(job), checklist,
        practice.prepare(job, interviews.upcoming(app.store, job_id=job.id), best, basis),
    )


def match_resume(app, job: Job, applied: datetime | None, profile: Profile,
                 resumes: dict[Path, str]) -> tuple[Fit, dict, str]:
    """Match the current attempt, even when a later submission was backdated."""
    receipts = app.store.receipts(job.id) if applied else []
    latest = next((item for item in reversed(receipts) if item["at"] == applied), {})
    files = latest.get("attachments", {}) if latest.get("confirmed") else {}
    original = submitted_resume(app.config.home / FOLDER, resumes, files.get("resume"))
    best = fits(job, original or resumes, profile.skills)[0]
    return best, files, "submitted" if original else "fallback" if files else "current"


def preview(app, job: Job) -> practice.Practice:
    """Prepare without writing files or reading the contact list."""
    rounds = interviews.upcoming(app.store, job_id=job.id)
    try:
        profile = load_profile(app.config)
        resumes = resume_texts(app.config, profile, strict=False)
        applied = prep.applied_on(app.store.history(job.id))
        best, _, basis = match_resume(app, job, applied, profile, resumes)
    except (OSError, HirejutsuError):
        return practice.prepare(job, rounds, None, "unavailable")
    return practice.prepare(job, rounds, best, basis)


def submitted_resume(folder: Path, resumes: dict[Path, str], file: dict | None) -> dict[Path, str]:
    """Read only the resume matching the confirmed filename and content."""
    if not file:
        return {}
    name = file["name"]
    if Path(name).name != name:
        return {}
    for path in [*resumes, folder / name]:
        if path.name != name:
            continue
        try:
            if sha256(path.read_bytes()).hexdigest() == file["sha256"]:
                return {path: resumes[path] if path in resumes else read_version(path)}
        except (OSError, HirejutsuError):
            continue
    return {}


def print_pack(console, pack: prep.Pack) -> None:
    """The pack in short: how much of the job your resume shows, the stories, the gaps and who you know there."""
    job = pack.job
    missing = prep.gaps(pack.evidence)
    console.print(Text(f"Interview prep for {job.title} at {job.company} (id {job.id})", style="bold"))
    if pack.evidence:
        shown = len(pack.evidence) - len(missing)
        console.print(f"Your resume shows {shown} of the {len(pack.evidence)} skills they ask for")
    else:
        console.print("No skills found in the job.")
    if pack.stories:
        console.print(Text("Stories to prepare: " + ", ".join(skill for skill, _ in pack.stories)))
    if missing:
        console.print(Text("Gaps: " + ", ".join(prep.skill_label(item) for item in missing)))
    console.print(Text(pack.years))
    if pack.people:
        console.print(Text(referrals.known_reason([person for person, _ in pack.people])))


def careers(config: Config, job: Job) -> str:
    """The web address of the company's careers page, or "" when it is not known."""
    board = careers_board(job, load_companies(config))
    return careers_page(board) if board else ""
