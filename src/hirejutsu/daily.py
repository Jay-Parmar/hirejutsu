"""Choosing the day's picks."""

from datetime import datetime, timedelta

from . import ai, referrals
from .config import Config
from .eligibility import applicant_notice, notice_days
from .http import Client
from .models import Job, Match, Profile
from .ranking import RANKING_DEFAULTS, SHORTLIST, pick, rank
from .sources.base import SEARCH_DEFAULTS
from .store import Store

STALE_AFTER_DAYS = 3


def candidates(store: Store, now: datetime) -> list[Job]:
    """New jobs that are still listed and were not picked on an earlier day."""
    shown = store.picked_job_ids(before=now.date())
    recent = store.find_jobs(statuses=["new"], seen_since=now - timedelta(days=STALE_AFTER_DAYS))
    return [job for job in recent if job.id not in shown and not job.closed_at]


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


def pick_today(store: Store, config: Config, profile: Profile, now: datetime, client: Client | None = None) -> list[Match]:
    """Rank today's candidates and record them. With ai.enabled an AI rescores a longer shortlist first."""
    settings = ranking_settings(config)
    network = referrals.load_network(config, strict=False)
    ai_settings = ai.load_settings(config)
    jobs = candidates(store, now)
    if ai_settings["enabled"]:
        shortlist = rank(jobs, profile, {**settings, "top": ai_settings["candidates"]}, now)
        rescored = ai.rerank(shortlist, profile, ai_settings, store, client or ai.make_client(ai_settings))
        matches = pick(network.rerank(rescored), settings["top"], settings["per_company"])
    elif network:
        # Any job ranked in full can move up when you know someone there.
        shortlist = rank(jobs, profile, {**settings, "top": max(settings["top"], SHORTLIST)}, now)
        matches = pick(network.rerank(shortlist), settings["top"], settings["per_company"])
    else:
        matches = rank(jobs, profile, settings, now)
    store.record_picks(now.date(), matches)
    return matches
