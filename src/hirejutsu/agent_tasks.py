"""Read-only follow-up and tracking summaries."""

from argparse import ArgumentTypeError
from datetime import datetime

from . import followups, referrals
from .agent_common import AgentError, job_id, pagination
from .app import App

PAGE_SIZE = 10
KINDS = ("due", "ask", "quiet")


def task_cursor(value: str) -> tuple[int, ...]:
    if value == "0":
        return -1, 0
    kind, _, number = value.partition(".")
    if kind == "step":
        event, _, recipient = number.partition(".")
        return len(KINDS), job_id(event), job_id(recipient, minimum=0)
    if kind not in KINDS:
        raise ArgumentTypeError("expected a task cursor")
    return KINDS.index(kind), job_id(number)


def register(sub) -> None:
    parser = sub.add_parser("tasks", help="list job IDs for follow-ups, referral asks and no replies")
    parser.add_argument("--steps", type=job_id, metavar="ID", help="show one job's step IDs without contact details")
    pagination(parser, task_cursor)
    parser.set_defaults(action=tasks)
    parser = sub.add_parser("stats", help="count jobs, picks and application outcomes")
    parser.set_defaults(action=stats)


def task_groups(app: App, now: datetime) -> tuple[dict[str, list[int]], dict[str, list[str]]]:
    """Preview the day's tasks without writing no-reply notes or drafts."""
    today = now.astimezone().date()
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    due, quiet = followups.pending_followups(app.store, settings, today)
    picks = app.store.picks(today)
    asks = followups.referral_asks(app.store, picks, referrals.load_network(app.config, strict=False)) if picks else []
    groups = {
        "due": [job_id for job_id, _, _ in due],
        "ask": list(dict.fromkeys(match.job.id for match, _ in asks)),
        "quiet": list(quiet),
    }
    steps = {str(number): [item.key for item in items] for number, items, _ in due}
    return {kind: ids for kind, ids in groups.items() if ids}, steps


def step_page(app: App, args) -> dict:
    """Return only step IDs, kinds and local dates for one job."""
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    rows = followups.for_job(app.store, args.steps, settings)
    if args.after is not None:
        if args.after[0] not in (-1, len(KINDS)):
            raise AgentError("invalid_cursor")
        rows = [item for item in rows if (item.origin_id, item.recipient) > args.after[1:]]
    end = args.page * PAGE_SIZE
    page = rows[end - PAGE_SIZE:end]
    if not page:
        return {}
    result = {"steps": []}
    for item in page:
        row = {"id": item.key, "kind": item.kind}
        if item.quiet:
            row["quiet"] = item.quiet.astimezone().date().isoformat()
        elif item.done:
            row["done"] = item.done.astimezone().date().isoformat()
        else:
            row["due"] = followups.due_date(item, settings["after_days"]).isoformat()
        result["steps"].append(row)
    if len(rows) > end:
        if args.after is not None:
            result["next_after"] = f"step.{page[-1].origin_id}.{page[-1].recipient}"
        else:
            result["next"] = args.page + 1
    return result


def tasks(app: App, args) -> dict:
    if args.steps:
        return step_page(app, args)
    if args.after and args.after[0] == len(KINDS):
        raise AgentError("invalid_cursor")
    groups, _ = task_groups(app, datetime.now().astimezone())
    if args.after is not None:
        # A due date or pick rank may change while working through the list.
        rows = [(index, number) for index, kind in enumerate(KINDS)
                for number in sorted(groups.get(kind, ())) if (index, number) > args.after]
        result = {}
        for index, number in rows[:PAGE_SIZE]:
            result.setdefault(KINDS[index], []).append(number)
        if len(rows) > PAGE_SIZE:
            index, number = rows[PAGE_SIZE - 1]
            result["next_after"] = f"{KINDS[index]}.{number}"
        return result
    rows = [(kind, job_id) for kind, ids in groups.items() for job_id in ids]
    end = args.page * PAGE_SIZE
    result = {}
    for kind, job_id in rows[end - PAGE_SIZE:end]:
        result.setdefault(kind, []).append(job_id)
    if len(rows) > end:
        result["next"] = args.page + 1
    return result


def stats(app: App, args) -> dict:
    counts = app.store.status_counts()
    applications = app.store.applications()
    responses = sum(answered for _, _, answered in applications)
    result = {"jobs": sum(counts.values()), "by_status": counts, "picks": app.store.pick_count(),
              "applications": len(applications), "interview_or_offer": responses}
    if applications:
        result["response_pct"] = round(100 * responses / len(applications))
    return result
