"""prep command: an interview prep pack for a job, from what hirejutsu knows about it and you."""

from datetime import datetime

from .. import prep, referrals
from ..applicant import load_applicant
from ..bank import Bank, load_bank
from ..companies import load_companies
from ..config import Config
from ..direct import careers_board, careers_page
from ..fit import fits, job_skills, resume_texts
from ..models import Job
from ..resume import load_profile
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
    show_saved(app, prep.save_pages(pack, app.config, datetime.now().astimezone().date()), args.open)
    return 0


def build_pack(app, job: Job) -> prep.Pack:
    """The pack for a job, from your resume and bullets, the job's history and the people you know."""
    config = app.config
    profile = load_profile(config)
    resumes = resume_texts(config, profile)
    best = fits(job, resumes, profile.skills)[0]
    asked = job_skills(job, profile.skills)
    path = bank_path(config)
    found = prep.evidence(job, asked, best, load_bank(path) if path.exists() else Bank())
    history = app.store.history(job.id)
    jobs = prep.company_jobs(app.store, job)
    resume = prep.sent_resume(config.home / FOLDER, job, prep.applied_on(history), best, len(resumes) > 1)
    people = referrals.load_network(config).at(job.company)
    return prep.Pack(
        job, history, found, prep.stories(found), prep.topics(job, asked), years_line(job, profile.years),
        prep.applications(jobs, job), prep.known_people(jobs, people, job), prep.recruiter_emails(jobs, job),
        careers(config, job), prep.questions(job),
        prep.checklist(job, resume, list(load_applicant(config).links.values())),
    )


def careers(config: Config, job: Job) -> str:
    """The web address of the company's careers page, or "" when it is not known."""
    board = careers_board(job, load_companies(config))
    return careers_page(board) if board else ""
