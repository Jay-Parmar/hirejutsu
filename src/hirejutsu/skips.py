"""Why you skipped jobs, and settings that would leave such jobs out of the picks."""

import re
from datetime import datetime, timedelta

from .models import Job
from .ranking import RANKING_DEFAULTS, has_term
from .store import Store

# The note that says why you skipped a job, as skipped_note writes it.
SKIPPED = re.compile(r"Skipped: (.+)")
# Only jobs skipped in the last this many days count, so a setting you changed soon shows in stats.
RECENT_DAYS = 30
# A reason needs this many skips before stats suggests a setting for it.
SUGGEST_AFTER = 3
SENIORITY = re.compile(r"\b(senior|seniority|years|experience)\b")
PLACE = re.compile(r"\b(onsite|on-site|on site|office|hybrid|relocation|relocate|location|commute|remote)\b")
SALARY = re.compile(r"\b(salary|pay|pays|paid|ctc|compensation)\b")


def skipped_note(reason: str) -> str:
    return f"Skipped: {reason}"


def skip_reasons(store: Store, now: datetime) -> dict[str, list[Job]]:
    """The reasons for the jobs you skipped lately, each with its jobs, most common first."""
    since = now - timedelta(days=RECENT_DAYS)
    reasons: dict[str, list[Job]] = {}
    for job in store.find_jobs(statuses=["skipped"]):
        reason = last_reason(store.history(job.id)) if job.status_at >= since else ""
        if reason:
            reasons.setdefault(reason, []).append(job)
    return dict(sorted(reasons.items(), key=lambda item: len(item[1]), reverse=True))


def last_reason(history: list) -> str:
    """The reason in the latest skip note of a job, in lower case without a full stop, or ""."""
    given = [found.group(1) for found in (SKIPPED.fullmatch(note) for _, _, note in history) if found]
    return " ".join(given[-1].lower().split()).rstrip(".!") if given else ""


def suggestion(reason: str, jobs: list[Job], ranking: dict) -> str:
    """A setting to try so jobs skipped for this reason are left out, or "" when the reason is unclear or rare."""
    if len(jobs) < SUGGEST_AFTER:
        return ""
    if SENIORITY.search(reason):
        return years_tip(ranking["max_years_over"])
    # A reason like "mumbai" names the place the jobs are in.
    if PLACE.search(reason) or all(has_term(job.location.lower(), reason) for job in jobs):
        return "check profile.locations and ranking.remote_from"
    if SALARY.search(reason):
        return "check ranking.min_salary"
    return ""


def years_tip(over: float | None) -> str:
    """max_years_over one lower, or on when it is off. At 0 already, profile.years may be too high."""
    if over is None:
        return f"try ranking.max_years_over: {RANKING_DEFAULTS['max_years_over']}"
    if over >= 1:
        return f"try ranking.max_years_over: {over - 1:g}"
    return "check profile.years"
