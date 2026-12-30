"""What works: how your applications went, as hirejutsu stats shows it."""

import statistics
from collections import Counter
from datetime import datetime, timezone

from ... import agent_coverage, usage
from ...commands.track import per_week
from ...followups import count
from ...learning import (
    FEW, Application, Group, answer_days, by_channel, by_score, by_timing, load_applications, resume_outcomes,
)
from ...ranking import RANKING_DEFAULTS
from ...skips import RECENT_DAYS, skip_reasons, suggestion
from ...store import STATUSES
from ..routes import Request, route

# How many of the companies you applied to most and of the reasons you skipped for stats names.
TOP = 5


@route("GET", "/api/automation")
def automation(request: Request) -> dict:
    store = request.app.store
    return {**usage.summary(store), "portals": usage.forms(store), "coverage": agent_coverage.recent(request.app, 30)}


@route("GET", "/api/stats")
def stats(request: Request) -> dict:
    """What hirejutsu stats shows: jobs by status, applications a week, the response rate and what gets answers."""
    store = request.app.store
    counts = store.status_counts()
    applied = store.applications()
    answered = sum(1 for _, _, got_answer in applied if got_answer)
    days = [at.astimezone().date() for _, at, _ in applied]
    applications = load_applications(store)
    # Applications by where and how, by how soon and by the score of the pick, each part with its groups.
    groups = (by_channel(applications), by_timing(applications), by_score(applications))
    parts = ([row(group) for group in found if group.applications] for found in groups)
    top = Counter(company for company, _, _ in applied).most_common(TOP)
    return {
        "statuses": [{"status": status, "jobs": counts.get(status, 0)} for status in STATUSES],
        "weeks": [{"week": f"{monday.day} {monday:%b}", "applied": number}
                  for monday, number in per_week(days, datetime.now().astimezone().date())],
        "applied": len(applied),
        "rate": f"{answered / len(applied):.0%}" if applied else "",
        "response": f"{answered} of {count(len(applied), 'application')} got an interview or offer",
        "picks": store.pick_count(),
        "top": [f"{company} ({number})" for company, number in top],
        "answers": [part for part in parts if part],
        "resumes": resume_outcomes(applications),
        "median": median(applications),
        "skips": skips(request),
        "recent": RECENT_DAYS,
    }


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
