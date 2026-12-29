"""Choosing the day's picks."""

from collections import Counter
from datetime import datetime, timedelta

from . import ai, direct, fit, learning, referrals
from .config import Config
from .eligibility import applicant_notice, notice_days
from .http import Client
from .models import Job, Match, Profile
from .ranking import RANKING_DEFAULTS, SHORTLIST, rank
from .sources.base import SEARCH_DEFAULTS
from .store import Store

STALE_AFTER_DAYS = 3


def candidates(store: Store, now: datetime) -> list[Job]:
    """New jobs that are still listed and were not picked on an earlier day."""
    shown = store.reviewed_postings(before=now.date())
    recent = store.find_jobs(statuses=["new"], seen_since=now - timedelta(days=STALE_AFTER_DAYS))
    return direct.prefer_hosted([job for job in recent if not job.closed_at], shown)


def ranking_settings(config: Config) -> dict:
    """The ranking section, with the search age limit and your notice period when ranking does not set its own."""
    settings = config.section("ranking", RANKING_DEFAULTS)
    if settings["max_age_days"] is None:
        settings["max_age_days"] = config.section("search", SEARCH_DEFAULTS)["max_age_days"]
    if isinstance(settings["notice_days"], str):
        settings["notice_days"] = notice_days(settings["notice_days"])
    if settings["notice_days"] is None:
        settings["notice_days"] = applicant_notice(config)
    return settings


def pick_today(store: Store, config: Config, profile: Profile, now: datetime, client: Client | None = None,
               *, allow_ai: bool = True) -> list[Match]:
    """Add today's picks. Local runs can bypass the configured AI scorer."""
    settings = ranking_settings(config)
    network = referrals.load_network(config, strict=False)
    lessons = learning.load_lessons(store, config, now)
    ai_settings = ai.load_settings(config) if allow_ai else None
    jobs = candidates(store, now)
    earlier = store.picks(now.date())
    if ai_settings and ai_settings["enabled"]:
        # Room for the earlier picks, which are likely on the shortlist again.
        shortlist = rank(jobs, profile, {**settings, "top": ai_settings["candidates"] + len(earlier)}, now)
        rescored = ai.rerank(shortlist, profile, ai_settings, store, client or ai.make_client(ai_settings))
        matches = pick_more(lessons.rerank(network.rerank(rescored)), earlier, settings["top"], settings["per_company"])
    else:
        # Any job ranked in full can move up when you know someone there.
        shortlist = lessons.rerank(network.rerank(rank_all(jobs, profile, settings, now)))
        matches = pick_more(shortlist, earlier, settings["top"], settings["per_company"])
    # Picks from job boards point you to the company's own site, where applications get read.
    matches = direct.point(matches, jobs, profile, settings, now, config)
    matches = fit.add_best_resume(matches, profile, config)
    return store.record_picks(now.date(), matches)


def first_number(today: list[Match], added: list[Match]) -> int:
    """Another run can append picks after ours, before the report is read."""
    return next(number for number, match in enumerate(today, 1) if match.job.id == added[0].job.id)


def rank_all(jobs: list[Job], profile: Profile, settings: dict, now: datetime) -> list[Match]:
    """Every shortlisted job that passes the filters, best first, without the top and per_company limits."""
    # The shortlist holds the larger of SHORTLIST and top, so asking for that many keeps the usual scores.
    size = max(SHORTLIST, settings["top"])
    return rank(jobs, profile, {**settings, "top": size, "per_company": size}, now)


def pick_more(matches: list[Match], earlier: list[Match], top: int, per_company: int) -> list[Match]:
    """Like ranking's pick for a day with earlier picks: no job picked twice and per_company over the whole day."""
    chosen: list[Match] = []
    ids = {match.job.id for match in earlier}
    seen = {match.job.posting_key for match in earlier}
    per = Counter(match.job.company.strip().lower() for match in earlier)
    for match in matches:
        if match.score <= 0 or len(chosen) >= top:
            break
        company = match.job.company.strip().lower()
        key = match.job.posting_key
        if match.job.id in ids or key in seen or per[company] >= per_company:
            continue
        seen.add(key)
        per[company] += 1
        chosen.append(match)
    return chosen
