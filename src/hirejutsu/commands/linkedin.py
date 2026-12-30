"""Find recent LinkedIn matches and prepare emails for the user to send."""

import argparse
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from rich.text import Text

from .. import outreach
from ..applicant import load_applicant
from ..config import Config, deep_merge
from ..contacts import Finder, published_contacts, site_domain, surest_first
from ..errors import HirejutsuError
from ..pipeline import fetch_all
from ..ranking import rank
from ..daily import ranking_settings
from ..resume import load_profile, resume_path
from ..sources.boards import LinkedIn
from .fetch import print_results
from .outreach import print_drafts, rewrite_with_ai
from .report import show_saved

DEFAULTS = {
    "hours": 24, "limit": 20, "max_searches": 12, "results": 25,
    "search": "duckduckgo", "max_people": 20, "remote_locations": [], "company_sites": {},
}
CACHE_AGE = timedelta(hours=1)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("must be a positive integer") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def register(sub) -> None:
    parser = sub.add_parser("linkedin-outreach", help="find LinkedIn jobs from the last 24 hours and draft recruiter emails")
    for flag, help_text in (
        ("hours", "LinkedIn posting window in hours (default 24)"),
        ("limit", "maximum matching companies to research (default 20)"),
        ("max-searches", "maximum keyword/location searches (default 12)"),
        ("results", "results requested per search (default 25)"),
    ):
        parser.add_argument(f"--{flag}", type=positive_int, help=help_text)
    parser.add_argument("--location", action="append", help="search this city/country; repeat for more locations")
    parser.add_argument("--search", choices=("duckduckgo", "tavily", "none"), help="public recruiter search provider")
    cached = parser.add_mutually_exclusive_group()
    cached.add_argument("--no-fetch", action="store_true", help="reuse LinkedIn window results fetched within the last hour")
    cached.add_argument("--saved-today", action="store_true", help="use already-saved LinkedIn listings dated today, without another LinkedIn request")
    parser.add_argument("--open", action="store_true", help="open the draft report")
    parser.add_argument("--refresh", action="store_true", help="rewrite emails even when a recent reply is cached")
    parser.set_defaults(func=linkedin_outreach)


def settings_for(config: Config, args) -> dict:
    settings = config.section("linkedin_outreach", DEFAULTS)
    for key in ("hours", "limit", "max_searches", "results", "search"):
        if getattr(args, key, None) is not None:
            settings[key] = getattr(args, key)
    for key in ("hours", "limit", "max_searches", "results", "max_people"):
        try:
            settings[key] = positive_int(settings[key])
        except argparse.ArgumentTypeError as exc:
            raise HirejutsuError(f"linkedin_outreach.{key}: {exc}") from exc
    if settings["search"] not in ("duckduckgo", "tavily", "none"):
        raise HirejutsuError("linkedin_outreach.search must be duckduckgo, tavily or none")
    if not isinstance(settings["remote_locations"], list):
        raise HirejutsuError("linkedin_outreach.remote_locations must be a list of countries/cities")
    if not isinstance(settings["company_sites"], dict):
        raise HirejutsuError("linkedin_outreach.company_sites must map company names to their official website URLs")
    for company, url in settings["company_sites"].items():
        if not isinstance(url, str) or urlparse(url).scheme not in ("http", "https") or not site_domain(url, str(company)):
            raise HirejutsuError(f"linkedin_outreach.company_sites: {company} needs a matching official website URL")
    return settings


def make_source(config: Config, client, settings: dict, locations=None) -> LinkedIn:
    """Override this workflow's source, preserving the user's normal daily configuration."""
    places = list(locations or config.section("profile").get("locations") or [])
    if not locations and any(str(place).lower() == "remote" for place in places):
        places += settings["remote_locations"]
    places = list(dict.fromkeys(places))
    data = deep_merge(config.data, {
        "profile": {"locations": places},
        "sources": {"linkedin": {
            "enabled": True, "hours_old": settings["hours"], "descriptions": True,
            "max_searches": settings["max_searches"], "results": settings["results"],
            "search_order": "round_robin",
        }},
    })
    return LinkedIn(Config(data, config.home), client)


def tag_value(job, prefix: str) -> str:
    return next((tag[len(prefix):] for tag in job.tags if tag.startswith(prefix)), "")


def cached_window_jobs(jobs: list, hours: int, now: datetime) -> list:
    """Reuse only documented, recently fetched server windows, not arbitrary dated LinkedIn rows."""
    kept = []
    for job in jobs:
        if job.source != "linkedin" or not job.description.strip():
            continue
        try:
            window = int(tag_value(job, "linkedin-window-hours:"))
            fetched = datetime.fromisoformat(tag_value(job, "linkedin-fetched-at:").replace("Z", "+00:00"))
            if fetched.tzinfo is None:
                continue
        except (ValueError, TypeError):
            continue
        if not (0 < window <= hours and now - CACHE_AGE <= fetched <= now):
            continue
        if job.posted_at is not None:
            cutoff = now - timedelta(hours=hours)
            precision = tag_value(job, "linkedin-date-precision:")
            if precision == "timestamp" and job.posted_at < cutoff:
                continue
            if precision == "day" and job.posted_at.date() < cutoff.date():
                continue
        kept.append(job)
    return kept


def saved_today_jobs(jobs: list, hours: int, now: datetime) -> list:
    """Dates starting inside today's UTC day are wholly inside a 24-hour window.

    For shorter windows, only exact timestamps with known precision can be accepted.
    A date-only midnight is never promoted to an exact publication time.
    """
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = now - timedelta(hours=hours)
    kept = []
    for job in jobs:
        if job.source != "linkedin" or not job.description.strip() or job.posted_at is None or job.last_seen is None:
            continue
        if not (start <= job.posted_at <= now and cutoff <= job.last_seen <= now):
            continue
        exact = tag_value(job, "linkedin-date-precision:") == "timestamp"
        if (exact and job.posted_at >= cutoff) or (not exact and start >= cutoff):
            kept.append(job)
    return kept


def _eligible(store, job, exclusions: set[str] | None = None) -> bool:
    if exclusions is None:
        exclusions = store.outreach_exclusions(outreach.EMAILED)
    return job.closed_at is None and job.key not in exclusions and job.posting_key not in exclusions


def linkedin_outreach(app, args) -> int:
    settings = settings_for(app.config, args)
    profile = load_profile(app.config)
    applicant = load_applicant(app.config)
    now = datetime.now(timezone.utc)
    source = make_source(app.config, app.client, settings, args.location)
    searches = source.searches()  # Validate locations/keywords before network requests.
    warnings = []
    metadata = {
        "requested_hours": settings["hours"], "search_provider": settings["search"],
        "planned_searches": searches, "attempted_searches": None, "completed_searches": None,
        "cached": args.no_fetch or args.saved_today,
        "window_note": "LinkedIn server posting window; dates may have day precision. Cached windows are as of their fetch time.",
        "coverage_note": "Published contacts found on the public pages searched; not a complete company staff directory.",
        "warnings": warnings,
    }
    if args.no_fetch or args.saved_today:
        app.console.print(f"Using saved LinkedIn listings for the requested {settings['hours']}-hour window; no LinkedIn requests.")
    else:
        app.console.print(f"LinkedIn: last {settings['hours']} hours, {len(searches)} planned keyword/location searches.")
        app.console.print("Remote roles are retrieved through city/country searches and checked against your location preferences.")
    if args.saved_today:
        jobs = saved_today_jobs(app.store.find_jobs(statuses=["new", "saved"]), settings["hours"], now)
        metadata["selection"] = "saved_linkedin_publication_dates_today"
        warnings.append("Using today's saved LinkedIn publication dates. LinkedIn was not requested again; descriptions and eligibility details may be missing.")
        metadata["window_note"] = "Saved listings dated today in UTC, inside the requested window; exact publication times are unknown unless explicitly recorded."
    elif args.no_fetch:
        jobs = cached_window_jobs(app.store.find_jobs(statuses=["new", "saved"]), settings["hours"], now)
        if not jobs:
            app.console.print("No reusable LinkedIn window results with descriptions from the last hour. "
                              "Run without --no-fetch.")
            return 1
    else:
        with app.console.status("Fetching recent LinkedIn jobs and descriptions..."):
            result = fetch_all([source], app.store, workers=1, now=now)[0]
        print_results(app.console, [result])
        if result.error:
            return 1
        metadata["attempted_searches"] = getattr(source, "attempted_searches", None)
        metadata["completed_searches"] = getattr(source, "completed_searches", None)
        if result.warning:
            warnings.append(result.warning)
        keys = {job.key for job in result.jobs}
        jobs = [job for job in app.store.find_jobs(statuses=["new", "saved"]) if job.key in keys]
        missing = sum(not job.description.strip() for job in jobs)
        if missing:
            warnings.append(f"Skipped {missing} LinkedIn listings without descriptions.")
            jobs = [job for job in jobs if job.description.strip()]
    exclusions = app.store.outreach_exclusions(outreach.EMAILED)
    jobs = [job for job in jobs if _eligible(app.store, job, exclusions)]
    metadata["result_window_fetch_times"] = sorted({tag_value(job, "linkedin-fetched-at:") for job in jobs
                                                  if tag_value(job, "linkedin-fetched-at:")})
    # The server already applied the hour window. Midnight-normalized day-only dates must
    # not be filtered again as if they represented exact publication timestamps.
    ranking = {**ranking_settings(app.config), "top": settings["limit"], "per_company": 1, "max_age_days": None}
    matches = rank(jobs, profile, ranking, now)
    metadata.update({"candidate_jobs": len(jobs), "matched_companies": len(matches),
                     "preferences": {"locations": profile.locations, "years": profile.years,
                                     "min_salary": ranking["min_salary"], "salary_currency": ranking["salary_currency"]}})
    outreach_settings = outreach.load_settings(app.config)
    key = outreach.search_key({**outreach_settings, "search": "tavily"})
    if settings["search"] == "tavily" and not key:
        warnings.append(f"{outreach_settings['search_key_env']} is not set; only job-post and known company-site contacts can be collected.")
    finder = Finder(app.client, key, search_provider=settings["search"], include_guesses=False,
                    max_people=settings["max_people"])
    drafts = []
    with app.console.status(f"Looking for published recruiting contacts at {len(matches)} companies..."):
        for match in matches:
            site = next((url for company, url in settings["company_sites"].items()
                         if company.lower() == match.job.company.lower()), "")
            if site:
                finder.domains[match.job.company.lower()] = site_domain(site, match.job.company)
            contacts = finder.contacts(match.job)
            people = finder.recruiters(match.job.company)
            if site and urlparse(site).path.strip("/"):
                page = finder.read_page(site, match.job.company)
                contacts = surest_first([*contacts, *published_contacts(
                    page, site, match.job.company, site_domain(site, match.job.company), people)])
            drafts.append(outreach.draft(match, contacts, people, profile, applicant, outreach_settings))
    warnings.extend(finder.warnings)
    if drafts and outreach_settings["ai"]:
        originals = [draft.body for draft in drafts]
        # Let the model personalize the introduction only. Keep the referral request
        # outside the rewrite and add it back verbatim after checking the result.
        for item in drafts:
            item.body = item.body.removesuffix(outreach.REFERRAL).rstrip()
        rewrite_with_ai(app, drafts, profile, refresh=args.refresh)
        for item, original in zip(drafts, originals):
            body = item.body.strip()
            if (item.match.job.url not in body
                    or re.search(r"\?|\b(call|meeting|chat|attached|enclosed|refer|referral)\b",
                                 body.replace(item.match.job.url, ""), re.I)):
                item.body = original
            else:
                item.body = f"{body}\n\n{outreach.REFERRAL}"
    print_drafts(app.console, drafts, now.astimezone().date())
    for warning in warnings:
        app.console.print(Text(f"Contact coverage: {warning}"))
    files = outreach.save_linkedin_drafts(drafts, app.config, now, resume_path=resume_path(app.config), metadata=metadata)
    show_saved(app, files, args.open)
    recipients = {contact.address.lower() for draft in drafts for contact in draft.contacts if contact.confidence != "guess"}
    app.console.print(f"Prepared {len(drafts)} job drafts with {len(recipients)} published recruiting addresses. Review the individual emails and send them yourself.")
    return 0
