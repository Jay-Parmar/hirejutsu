"""fit command."""

from datetime import datetime

from rich.text import Text

from ..daily import candidates, ranking_settings
from ..fit import OTHER, Fit, fits, resume_texts
from ..models import Job
from ..ranking import CLOSE_TITLE, _years_asked, breakdown
from ..resume import load_profile
from .track import add_ids, find_job, todays_picks


def register(sub) -> None:
    parser = sub.add_parser("fit", help="show which of a job's skills your resume shows and which it doesn't")
    add_ids(parser, nargs=1)
    parser.set_defaults(func=fit)


def fit(app, args) -> int:
    job = find_job(app.store, args.ids[0], todays_picks(app.store) if args.today else None)
    profile = load_profile(app.config)
    ranked = fits(job, resume_texts(app.config, profile), profile.skills)
    best = ranked[0]
    console = app.console
    console.print(Text(f"{job.title} at {job.company} (id {job.id})"))
    console.print(Text(resume_line(ranked)))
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
    now = datetime.now().astimezone()
    title = breakdown(job, candidates(app.store, now), profile, ranking_settings(app.config), now).parts["title"]
    console.print(Text(title_line(title, profile.titles)))
    return 0


def resume_line(ranked: list[Fit]) -> str:
    """Like "Best resume: backend.pdf, fit 0.78 (resume.pdf 0.70)", or how your one resume fits."""
    best, *others = ranked
    if not others:
        return f"Resume: {best.path.name}, fit {best.score:.2f}"
    rest = ", ".join(f"{other.path.name} {other.score:.2f}" for other in others)
    return f"Best resume: {best.path.name}, fit {best.score:.2f} ({rest})"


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


def title_line(similarity: float, titles: list[str]) -> str:
    """Whether the job title is close to the titles you want, as ranking judges it."""
    if not titles:
        return "Title: you have no target titles"
    close = "close to" if similarity >= CLOSE_TITLE else "not close to"
    return f"Title: {close} your target titles ({', '.join(titles)})"
