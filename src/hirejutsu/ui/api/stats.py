"""What works: how your applications went, as hirejutsu stats shows it."""

import statistics
from collections import Counter
from datetime import datetime, timezone

from ... import agent_coverage, usage
from ...commands.track import per_week
from ...followups import count
from ...learning import (
    ANSWERS, CHANNEL_MIN, FEW, LEARNING_DEFAULTS, Application, Group, answer_days, by_channel, by_score, by_timing,
    channels, load_applications, outcomes, resume_outcomes,
)
from ...ranking import RANKING_DEFAULTS
from ...skips import RECENT_DAYS, skip_reasons, suggestion
from ...store import STATUSES
from ..routes import Request, route
from .goals import progress

# How many of the companies you applied to most and of the reasons you skipped for stats names.
TOP = 5


@route("GET", "/api/automation")
def automation(request: Request) -> dict:
    store = request.app.store
    return {**usage.summary(store), **usage.forms(store), "coverage": agent_coverage.recent(request.app, 30)}


@route("GET", "/api/stats")
def stats(request: Request) -> dict:
    """What hirejutsu stats shows: jobs by status, applications a week, the response rate and what gets answers."""
    store = request.app.store
    counts = store.status_counts()
    applied = store.applications()
    answered = sum(1 for _, _, got_answer in applied if got_answer)
    applications = load_applications(store)
    now = datetime.now(timezone.utc)
    learning = request.app.config.section("learning", LEARNING_DEFAULTS)
    days = learning["wait_days"]
    # Applications by where and how, by how soon and by the score of the pick, each part with its groups.
    groups = (by_channel(applications), by_timing(applications), by_score(applications))
    parts = ([row(group) for group in found if group.applications] for found in groups)
    top = Counter(company for company, _, _ in applied).most_common(TOP)
    return {
        "goals": progress(request.app, store.picks(now.astimezone().date()), now),
        "statuses": [{"status": status, "jobs": counts.get(status, 0)} for status in STATUSES],
        "weeks": weekly_activity(applications, now),
        "applied": len(applied),
        "rate": f"{answered / len(applied):.0%}" if applied else "",
        "response": f"{answered} of {count(len(applied), 'application')} got an interview or offer",
        "picks": store.pick_count(),
        "top": [f"{company} ({number})" for company, number in top],
        "answers": [part for part in parts if part],
        "comparison": {
            "days": days, "minimum": FEW, "channel_minimum": CHANNEL_MIN, "enabled": learning["enabled"],
            "channels": [
                {"label": group.label, "jobs": len(group.applications),
                 "window": outcomes(group.applications, now, days).comparison()}
                for group in channels(applications).values() if group.applications
            ],
        },
        "resumes": resume_outcomes(applications, now, days),
        "median": median(applications),
        "skips": skips(request),
        "recent": RECENT_DAYS,
    }


def weekly_activity(applications: list[Application], now: datetime) -> list[dict]:
    """Count submissions and first outcomes in the local week each happened."""
    today = now.astimezone().date()
    dates = {key: [] for key in ("applied", *ANSWERS)}
    for item in applications:
        if item.submission_known and item.applied <= now:
            dates["applied"].append(item.applied.astimezone().date())
        for status, at in item.milestones.items():
            if at <= now:
                dates[status].append(at.astimezone().date())
    rows = {}
    for status, days in dates.items():
        for monday, number in per_week(days, today):
            rows.setdefault(monday, {"week": f"{monday.day} {monday:%b}"})[status] = number
    return list(rows.values())


def row(group: Group) -> dict:
    """A group of applications as a row of what gets answers, with its answer rate unless it has too few to tell."""
    return {
        "label": group.label,
        "jobs": len(group.applications),
        "answers": group.answers,
        "rate": "too few to tell" if group.too_few else f"{group.rate:.0%}",
        "share": None if group.too_few else round(group.rate, 3),
    }


def median(applications: list[Application]) -> str:
    """How many days answers took, the middle one as stats says it, or "" before any answer came."""
    days = answer_days(applications)
    if not days:
        return ""
    few = ", too few to tell" if len(days) < FEW else ""
    return f"Median days until an answer: {statistics.median(days):g} (from {count(len(days), 'answer')}{few})"


def skips(request: Request) -> list[dict]:
    """Why you skipped jobs lately, most common first, with a setting to try for the clear reasons."""
    reasons = skip_reasons(request.app.store, datetime.now(timezone.utc))
    ranking = request.app.config.section("ranking", RANKING_DEFAULTS)
    rows = [{"reason": reason, "skips": len(jobs), "tip": suggestion(reason, jobs, ranking)}
            for reason, jobs in reasons.items()]
    # Like stats, the most common reasons and any other with a setting to try.
    return [found for number, found in enumerate(rows) if number < TOP or found["tip"]]
