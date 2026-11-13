"""New job alerts: which of the jobs a quick check finds are worth telling you about right away."""

from datetime import datetime

from . import fit, learning, referrals
from .companies import ATSES, read_starred, same_company
from .config import Config
from .daily import candidates, pick_more, rank_all, ranking_settings
from .errors import HirejutsuError
from .models import Match, Profile
from .ranking import pick
from .sources import available
from .sources.boards import Board
from .store import Store

ALERTS_DEFAULTS = {
    # The company career pages, where jobs show up first.
    "sources": list(ATSES),
    "min_score": None,
    "max_per_run": 5,
}


def load_settings(config: Config) -> dict:
    """The alerts section over its defaults. A source that must not be read every few hours is an error."""
    settings = config.section("alerts", ALERTS_DEFAULTS)
    classes = available()
    for name in settings["sources"]:
        if name == "remotive":
            raise HirejutsuError("Take remotive out of alerts.sources. Remotive allows 4 calls a day.")
        if name in classes and issubclass(classes[name], Board):
            raise HirejutsuError(f"Take {name} out of alerts.sources. The big job boards block frequent searches.")
    return settings


def pick_alerts(store: Store, config: Config, profile: Profile, now: datetime, since: datetime) -> list[Match]:
    """Add the jobs first seen since then that are worth an alert to today's picks, and return them best first."""
    settings = ranking_settings(config)
    alerts = load_settings(config)
    # Jobs where you know someone move up here too, as they do in the daily picks.
    network = referrals.load_network(config, strict=False)
    lessons = learning.load_lessons(store, config, now)
    ranked = lessons.rerank(network.rerank(rank_all(candidates(store, now), profile, settings, now)))
    needed = score_needed(ranked, settings, alerts)
    starred = read_starred(config.home)
    alerted = store.alerted_job_ids()
    fresh = [
        match for match in ranked
        if match.job.first_seen >= since and match.job.id not in alerted
        and (match.score >= needed or is_starred(match.job.company, starred))
    ]
    matches = pick_more(fresh, store.picks(now.date()), alerts["max_per_run"], settings["per_company"])
    matches = fit.add_best_resume(matches, profile, config)
    store.record_picks(now.date(), matches)
    store.record_alerts([match.job.id for match in matches], now)
    return matches


def score_needed(ranked: list[Match], settings: dict, alerts: dict) -> float:
    """alerts.min_score, or else the score of the last job on the daily top list, so a job as good would make it."""
    if alerts["min_score"] is not None:
        return alerts["min_score"]
    best = pick(ranked, settings["top"], settings["per_company"])
    # Until the list is full, any job that passes the filters would make it.
    return best[-1].score if best and len(best) == settings["top"] else 0.0


def is_starred(company: str, starred: list[str]) -> bool:
    return any(same_company(company, name) for name in starred)
