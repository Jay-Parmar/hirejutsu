"""Read-only follow-up and tracking summaries."""

from datetime import datetime

from . import followups, referrals
from .agent_common import positive
from .app import App

PAGE_SIZE = 10


def register(sub) -> None:
    parser = sub.add_parser("tasks", help="list job IDs for follow-ups, referral asks and no replies")
    parser.add_argument("--page", type=positive, default=1)
    parser.set_defaults(action=tasks)
    parser = sub.add_parser("stats", help="count jobs, picks and application outcomes")
    parser.set_defaults(action=stats)


def task_groups(app: App, now: datetime) -> dict[str, list[int]]:
    """Preview the day's tasks without writing no-reply notes or drafts."""
    today = now.astimezone().date()
    settings = app.config.section("followups", followups.FOLLOWUPS_DEFAULTS)
    after = settings["after_days"]
    due, quiet = [], []
    for job_id, history in app.store.histories().items():
        active = followups.open_followups(history, after)
        if followups.no_reply(active, settings, today):
            quiet.append(job_id)
            continue
        if any(at.astimezone().date() == today and followups.NO_REPLY.fullmatch(note) for _, at, note in history):
            quiet.append(job_id)
        for item in active:
            if not item.done and followups.due_date(item, after) <= today:
                due.append((item.at, job_id))
                break

    picks = app.store.picks(today)
    asks = followups.referral_asks(app.store, picks, referrals.load_network(app.config, strict=False)) if picks else []
    groups = {
        "due": [job_id for _, job_id in sorted(due)],
        "ask": list(dict.fromkeys(match.job.id for match, _ in asks)),
        "quiet": quiet,
    }
    return {kind: ids for kind, ids in groups.items() if ids}


def tasks(app: App, args) -> dict:
    groups = task_groups(app, datetime.now().astimezone())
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
