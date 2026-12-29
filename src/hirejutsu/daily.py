"""Choosing the day's picks."""

import logging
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

log = logging.getLogger(__name__)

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
    enabled = ai_settings and ai_settings["enabled"]
    margin = ai_settings["borderline_margin"] if enabled else None
    if enabled and margin is None:
        # Room for the earlier picks, which are likely on the shortlist again.
        shortlist = rank(jobs, profile, {**settings, "top": ai_settings["candidates"] + len(earlier)}, now)
        shortlist = ai.rerank(shortlist, profile, ai_settings, store, client or ai.make_client(ai_settings))
    else:
        shortlist = rank_all(jobs, profile, settings, now)
    ranked = lessons.rerank(network.rerank(shortlist))
    top, per_company = settings["top"], settings["per_company"]
    if margin is None:
        matches = pick_more(ranked, earlier, top, per_company)
    else:
        eligible = pick_more(ranked, earlier, len(ranked), per_company)
        matches = eligible[:max(0, top)]
        selected = borderline_ids(eligible, top, ai_settings)
        before = {match.job.id for match in matches}
        if selected:
            # Blend the original scores so referral and learning adjustments still apply in full.
            batch = [match for match in shortlist if match.job.id in selected]
            scores = ai.rerank(batch, profile, ai_settings, store, client or ai.make_client(ai_settings))
            updates = {match.job.id: match for match in scores}
            combined = [updates.get(match.job.id, match) for match in shortlist]
            ranked = lessons.rerank(network.rerank(combined))
            matches = pick_more(ranked, earlier, top, per_company)
        changed = len(before.difference(match.job.id for match in matches))
        log.info("Borderline scoring selected %d of %d roles and changed %d of %d local picks",
                 len(selected), len(eligible), changed, len(before))
    # Picks from job boards point you to the company's own site, where applications get read.
    matches = direct.point(matches, jobs, profile, settings, now, config)
    matches = fit.add_best_resume(matches, profile, config)
    return store.record_picks(now.date(), matches)


def borderline_ids(eligible: list[Match], top: int, settings: dict) -> set[int]:
    """Compare the closest scores only when another role could take the last slot."""
    if not 0 < top < len(eligible) or not settings["weight"] or settings["candidates"] <= 0:
        return set()
    cutoff = eligible[top - 1].score

    def distance(match: Match) -> float:
        return round(abs(match.score - cutoff), 3)

    margin = settings["borderline_margin"]
    if distance(eligible[top]) > margin:
        return set()
    close = [match for match in eligible if distance(match) <= margin]
    return {match.job.id for match in sorted(close, key=distance)[:settings["candidates"]]}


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
