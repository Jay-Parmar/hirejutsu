"""fit command."""

from rich.text import Text

from ..fit import OTHER, fits, resume_texts
from ..models import Job
from ..ranking import _years_asked
from ..resume import load_profile
from .track import add_ids, find_job, todays_picks


def register(sub) -> None:
    parser = sub.add_parser("fit", help="show which of a job's skills your resume shows and which it doesn't")
    add_ids(parser, nargs=1)
    parser.set_defaults(func=fit)


def fit(app, args) -> int:
    job = find_job(app.store, args.ids[0], todays_picks(app.store) if args.today else None)
    profile = load_profile(app.config)
    best = fits(job, resume_texts(app.config, profile), profile.skills)[0]
    console = app.console
    console.print(Text(f"{job.title} at {job.company} (id {job.id})"))
    if best.shown:
        console.print("Skills your resume shows")
        for skill, line in best.shown:
            console.print(Text(f"  {skill}: {line}"))
    if best.missing:
        console.print("The job asks for these and your resume doesn't show them")
        for skill, part in best.missing:
            console.print(Text(f"  {skill}" if part == OTHER else f"  {skill} ({part})"))
    elif best.shown:
        console.print("Your resume shows every skill the job names.")
    else:
        console.print("No skills found in the job.")
    console.print(years_line(job, profile.years))
    return 0


def years_line(job: Job, years: float | None) -> str:
    """Like "Years: the job asks 5+, you have 6"."""
    asked = _years_asked(f"{job.title}\n{job.description}".lower())
    if asked is None:
        wanted = "the job doesn't say"
    else:
        low, high = asked
        wanted = f"the job asks {low}+" if high is None else f"the job asks {low}-{high}"
    have = "your resume doesn't say" if years is None else f"you have {years:g}"
    return f"Years: {wanted}, {have}"
