"""Small job lookups for the agent CLI."""

from datetime import date
from urllib.parse import urlsplit

from . import agent_coverage, saved_searches, tailor
from .agent_common import AgentError, job_id, pagination, positive, short
from .app import App
from .applications import job_target
from .bank import Bank, load_bank
from .destinations import manual_destination
from .errors import HirejutsuError
from .fit import OPTIONAL, fits, resume_texts
from .job_search import cursor_for, search_cursor
from .models import Job
from .report import salary
from .resume import load_profile
from .store import AGE_WINDOWS, STATUSES

PAGE_SIZE = 5
SEARCH_IDS = 50
CHUNK = 800


def register(sub) -> None:
    parser = sub.add_parser("coverage", help="measure playbook coverage of recent picks")
    parser.add_argument("--days", type=positive, default=30, help="local days to include (1 to 365)")
    parser.set_defaults(action=agent_coverage.coverage)

    parser = sub.add_parser("search", help="find postings by title, company, place or #ID")
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument("--status", choices=STATUSES, default="")
    parser.add_argument("--age", choices=AGE_WINDOWS, default="", help="posted in 24h or 7 days, or first seen in 24h")
    parser.add_argument("--remote", action="store_true", help="only confirmed remote jobs")
    parser.add_argument("--open", action="store_true", help="exclude closed postings")
    pagination(parser, search_cursor)
    parser.add_argument("--ids", action="store_true", help="return only job IDs")
    parser.set_defaults(action=search)

    parser = sub.add_parser("searches", help="new saved-search counts, or matching job IDs for one search")
    parser.add_argument("id", nargs="?", type=job_id)
    parser.add_argument("--after", type=search_cursor, metavar="CURSOR", help="0 to start, then use next_after")
    parser.set_defaults(action=searches)

    parser = sub.add_parser("today", help="list today's picks in rank order")
    parser.add_argument("--page", type=positive, default=1)
    parser.add_argument("--ids", action="store_true", help="return only job IDs")
    parser.set_defaults(action=today)

    parser = sub.add_parser("job", help="inspect a saved posting")
    parser.add_argument("id", type=job_id)
    parser.add_argument("--url", action="store_true")
    parser.add_argument("--fit", action="store_true", help="compare resume versions locally")
    parser.add_argument("--description", action="store_true", help="read up to 800 characters")
    parser.add_argument("--offset", type=int, help="continue a description at this character")
    parser.set_defaults(action=details)


def summary(app: App, job: Job) -> dict:
    item = {"id": job.id, "title": short(job.title, 72), "company": short(job.company, 48), "status": job.status}
    if job.location:
        item["place"] = short(job.location, 48)
    if job.remote is not None:
        item["remote"] = job.remote
    if job.closed_at:
        item["closed"] = True
    elif job.status in ("new", "saved") and (target := job_target(app, job)):
        item["portal"] = target[0]
    return item


def page(app: App, args, jobs: list[Job], more: bool) -> dict:
    data = {"ids": [job.id for job in jobs]} if args.ids else {"jobs": [summary(app, job) for job in jobs]}
    if more:
        data["next"] = args.page + 1
    return data


def search(app: App, args) -> dict:
    if len(args.text) > 256:
        raise AgentError("query_too_long")
    jobs, _ = app.store.search_jobs(
        args.text, args.status, limit=PAGE_SIZE + 1, offset=(args.page - 1) * PAGE_SIZE,
        age=args.age, remote_only=args.remote, open_only=args.open, after=args.after, count=False,
    )
    more = len(jobs) > PAGE_SIZE
    data = page(app, args, jobs[:PAGE_SIZE], more and args.after is None)
    if more and args.after is not None:
        data["next_after"] = cursor_for(jobs[PAGE_SIZE - 1], args.age)
    return data


def searches(app: App, args) -> dict:
    if args.id is None:
        if args.after is not None:
            raise AgentError("missing_search_id")
        return saved_searches.unread(app.store)
    search = saved_searches.find(app.store, args.id)
    if not search:
        raise AgentError("unknown_search")
    jobs, _ = app.store.search_jobs(
        **search.filters(), limit=SEARCH_IDS + 1, offset=0, after=args.after, count=False,
    )
    data = {"ids": [job.id for job in jobs[:SEARCH_IDS]]}
    if len(jobs) > SEARCH_IDS:
        data["next_after"] = cursor_for(jobs[SEARCH_IDS - 1], search.age)
    return data


def today(app: App, args) -> dict:
    picks = app.store.picks(date.today())
    start = (args.page - 1) * PAGE_SIZE
    selected = picks[start:start + PAGE_SIZE]
    data = page(app, args, [match.job for match in selected], start + PAGE_SIZE < len(picks))
    if not args.ids:
        for item, match in zip(data["jobs"], selected):
            item["score"] = round(match.score, 2)
    return data


def details(app: App, args) -> dict:
    if args.offset is not None and (not args.description or args.offset < 0):
        raise AgentError("invalid_offset")
    job = app.store.get_job(args.id)
    if job is None:
        raise AgentError("unknown_job")
    # Don't repeat the job summary on every description chunk.
    if args.offset:
        data = {"id": job.id}
    else:
        data = summary(app, job)
        data["source"] = short(job.source, 32)
        if ("portal" not in data and not job.closed_at and job.status in ("new", "saved")
                and (manual := manual_destination(job.url))):
            data["manual"] = manual[0]
        if pay := salary(job):
            data["salary"] = short(pay, 64)
    if args.url:
        data["url"] = posting_url(job.url)
    if args.fit:
        data["fit"] = fit_summary(app, job)
    if args.description:
        start = args.offset or 0
        text = " ".join(job.description.split())
        data["description"] = text[start:start + CHUNK]
        if start + CHUNK < len(text):
            data["next_offset"] = start + CHUNK
    return data


def posting_url(url: str) -> str:
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise AgentError("invalid_url") from None
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise AgentError("invalid_url")
    if len(url) > 2048:
        raise AgentError("url_too_long")
    return url


def fit_summary(app: App, job: Job) -> dict:
    try:
        profile = load_profile(app.config)
        best = fits(job, resume_texts(app.config, profile), profile.skills)[0]
    except (HirejutsuError, OSError) as exc:
        raise AgentError("resume_unavailable") from exc
    result = {"score": round(best.score, 2), "matched": len(best.shown)}
    for skill, part in best.missing[:6]:
        key = "optional" if part == OPTIONAL else "missing"
        result.setdefault(key, []).append(short(skill, 40))
    if len(best.missing) > 6:
        result["more"] = len(best.missing) - 6
    return result


def answer_context(app, number: int) -> dict:
    """Only matching examples from the local bullet bank."""
    job = app.store.get_job(number)
    if job is None:
        raise AgentError("unknown_job")
    return examples_for(job, answer_bank(app))


def answer_bank(app) -> Bank:
    path = tailor.bank_path(app.config)
    return load_bank(path) if path.exists() else Bank()


def examples_for(job: Job, bank: Bank) -> dict:
    wanted = tailor.wanted(job, bank)
    examples = {}
    for entry in [*bank.work, *bank.projects]:
        for bullet in entry.bullets:
            score = tailor.fit(bullet, wanted)
            if any(score):
                text = short(bullet.text, 180)
                examples[text] = max(score, examples.get(text, (0, 0)))
    return {
        "company": short(job.company, 48), "title": short(job.title, 72),
        "skills": [short(skill, 40) for skill in list(wanted.skills)[:6]],
        "bullets": sorted(examples, key=examples.get, reverse=True)[:3],
    }
