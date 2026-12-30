"""Pick and prepare jobs without opening reports or calling a model."""

from collections import Counter
from datetime import date, datetime

from .agent_common import AgentError, job_id
from .agent_state import recover_runner
from .app import App
from .applications import job_target
from .commands.applications import prepare_one
from .commands.fetch import fetch_jobs
from .daily import pick_today
from .errors import ConfigError, HirejutsuError
from .pipeline import fetch_problem
from .resume import load_profile


def register(sub) -> None:
    parser = sub.add_parser("run", help="pick from saved jobs using local ranking")
    parser.add_argument("--fetch", action="store_true", help="fetch enabled sources first")
    parser.add_argument("--prepare", action="store_true", help="prepare today's unplanned applications")
    parser.set_defaults(action=run)

    parser = sub.add_parser("prepare", help="prepare specific jobs or today's unplanned applications")
    parser.add_argument("ids", nargs="*", type=job_id, metavar="ID")
    parser.set_defaults(action=prepare)


def run(app: App, args) -> dict:
    config = app.config
    try:
        profile = load_profile(config)
    except ConfigError:
        raise
    except (HirejutsuError, OSError) as exc:
        raise AgentError("resume_unavailable") from exc
    result = {}
    if args.fetch:
        worker = getattr(args, "operation", None) == "worker"
        waiting = app.store.retry_times(datetime.now().astimezone()) if worker else {}
        sources = fetch_jobs(app, defer=set(waiting)) if waiting else fetch_jobs(app)
        if problem := fetch_problem(sources):
            raise AgentError(problem)
        failed = sum(bool(source.error) for source in sources)
        result["fetch"] = {"new": sum(source.added for source in sources)}
        if failed:
            result["fetch"]["failed"] = failed
        warnings = sum(bool(source.warning) for source in sources)
        if warnings:
            result["fetch"]["warnings"] = warnings
    now = datetime.now().astimezone()
    result["added"] = len(pick_today(app.store, config, profile, now, allow_ai=False))
    if args.prepare:
        result.update(plan(app, now.date()))
    return result


def prepare(app: App, args) -> dict:
    return plan(app, date.today(), args.ids)


def plan(app: App, day: date, ids: list[int] | None = None) -> dict:
    """Only an explicit job ID can replace a previous plan."""
    interrupted = recover_runner(app)
    selected = dict.fromkeys(ids) if ids else [
        match.job.id for match in app.store.picks(day)
        if match.job.status in ("new", "saved") and not match.job.closed_at and job_target(app, match.job)
    ]
    planned = kept = 0
    issues = Counter()
    sample = []
    for number in selected:
        previous = app.store.application(number)
        if previous and not ids:
            kept += 1
            continue
        record = prepare_one(app, number)
        if record["status"] == "blocked" and "portal" not in record:
            issues[record.get("reason", "prepare_failed")] += 1
            if len(sample) < 5:
                sample.append(number)
        elif previous and previous == app.store.application(number):
            kept += 1
        else:
            planned += 1
    result = {"planned": planned}
    if interrupted:
        result["interrupted"] = interrupted
    if kept:
        result["kept"] = kept
    if issues:
        result.update(issues=dict(issues), issue_ids=sample)
    return result
