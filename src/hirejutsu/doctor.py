"""Checks that a setup is ready for the daily run."""

import importlib.util
import os
import sys

from . import ai, http, notify, outreach, referrals, schedule
from .applicant import applicant_path, load_applicant
from .bank import load_bank
from .config import CONFIG_NAME, load_config
from .errors import HirejutsuError
from .resume import load_profile, read_version, resume_paths
from .sources import load_sources
from .sources.boards import Board
from .tailor import bank_path

OK, WARN, FAIL = "ok", "warn", "fail"
FEW_SKILLS = 5
# The env var holding each notify channel's secret. ntfy only needs one for private topics.
CHANNEL_SECRETS = {"email": "password", "telegram": "bot_token", "discord": "webhook_url", "slack": "webhook_url"}


def run_checks(app) -> list[tuple[str, str, str]]:
    """(status, part, detail) for every part of the setup. Later parts are skipped if the config is broken."""
    results = [check_python(), check_config(app)]
    if results[-1][0] == FAIL:
        return results
    checks = (
        check_resume, check_applicant, check_sources, check_last_fetch, check_schedule, check_notify, check_ai,
        check_outreach, check_referrals, check_tailor, check_sites,
    )
    for check in checks:
        try:
            results.append(check(app))
        except HirejutsuError as exc:
            results.append((FAIL, check.__name__.removeprefix("check_").replace("_", " "), str(exc)))
    return results


def check_python() -> tuple[str, str, str]:
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    return (OK if sys.version_info >= (3, 10) else FAIL), "python", f"Python {version}"


def check_config(app) -> tuple[str, str, str]:
    path = app.home / CONFIG_NAME
    if not path.exists():
        return FAIL, "config", f"no {path}, run 'hirejutsu init'"
    try:
        load_config(app.home)
    except HirejutsuError as exc:
        return FAIL, "config", str(exc)
    return OK, "config", str(path)


def check_resume(app) -> tuple[str, str, str]:
    profile = load_profile(app.config)
    versions = [read_version(path) for path in resume_paths(app.config)[1:]]
    years = f", {profile.years:g} years" if profile.years else ""
    titles = f", {', '.join(profile.titles)}" if profile.titles else ""
    more = f", {len(versions)} more {'version' if len(versions) == 1 else 'versions'}" if versions else ""
    detail = f"{len(profile.skills)} skills{titles}{years}{more}"
    if len(profile.skills) < FEW_SKILLS:
        return WARN, "resume", f"{detail}. Add skills under profile.skills, see 'hirejutsu resume'"
    return OK, "resume", detail


def check_applicant(app) -> tuple[str, str, str]:
    if not applicant_path(app.config).exists():
        return WARN, "applicant", "no details for forms and emails, run 'hirejutsu applicant --edit'"
    details = load_applicant(app.config)
    if details.missing():
        return WARN, "applicant", f"missing {', '.join(details.missing())}, see 'hirejutsu applicant'"
    jobs = "1 job" if len(details.work) == 1 else f"{len(details.work)} jobs"
    schools = "1 school" if len(details.education) == 1 else f"{len(details.education)} schools"
    return OK, "applicant", f"{details.name}, {jobs}, {schools}"


def source_available(source) -> bool:
    """A missing optional dependency only prevents fetching its own boards."""
    return not isinstance(source, Board) or importlib.util.find_spec("jobspy") is not None


def check_sources(app) -> tuple[str, str, str]:
    enabled = load_sources(app.config, app.client)
    if not enabled:
        return FAIL, "sources", "none are on, see 'hirejutsu sources'"
    detail = f"{len(enabled)} on: {', '.join(source.name for source in enabled)}"
    if not all(source_available(source) for source in enabled):
        return FAIL, "sources", f"{detail}. The big job boards need: pip install -e \".[jobspy]\""
    return OK, "sources", detail


def check_last_fetch(app) -> tuple[str, str, str]:
    rows = app.store.last_fetches()
    if not rows:
        return WARN, "last fetch", "never, run 'hirejutsu run'"
    failed = [row["source"] for row in rows if row["outcome"] == "failed"]
    partial = [row["source"] for row in rows if row["outcome"] == "partial"]
    unknown = [row["source"] for row in rows if row["outcome"] == "unknown"]
    when = max(row["started_at"] for row in rows)[:16].replace("T", " ")
    notes = [f"{label}: {', '.join(names)}" for label, names in (
        ("failed", failed), ("partial", partial), ("check", unknown),
    ) if names]
    if notes:
        return WARN, "last fetch", f"{when} UTC, {', '.join(notes)}. See 'hirejutsu sources'"
    return OK, "last fetch", f"{when} UTC"


def check_schedule(app) -> tuple[str, str, str]:
    rows = schedule.status()
    watch = schedule.watch_status()
    if rows is None:
        if watch:
            return WARN, "schedule", "only the watch is scheduled, run 'hirejutsu schedule install' for the daily run"
        return WARN, "schedule", "not scheduled, run 'hirejutsu schedule install'"
    detail = f"next run {dict(rows).get('Next run', '?')}"
    if watch:
        detail += f", watch next run {dict(watch).get('Next run', '?')}"
    return OK, "schedule", detail


def check_notify(app) -> tuple[str, str, str]:
    enabled = [name for name in notify.SENDERS if notify.channel_settings(app.config, name)["enabled"]]
    if not enabled:
        return OK, "notify", "off"
    missing = []
    for name in enabled:
        settings = notify.channel_settings(app.config, name)
        key = CHANNEL_SECRETS.get(name)
        if key and not settings[key] and not os.environ.get(settings[f"{key}_env"] or ""):
            missing.append(settings[f"{key}_env"] or f"notify.{name}.{key}_env")
    if missing:
        return FAIL, "notify", f"{', '.join(enabled)} on, but not set: {', '.join(missing)}"
    return OK, "notify", ", ".join(enabled)


def check_ai(app) -> tuple[str, str, str]:
    settings = ai.load_settings(app.config)
    if not settings["enabled"]:
        return OK, "ai", "off"
    if ai_key_missing(settings):
        return FAIL, "ai", f"on, but {settings['api_key_env']} is not set"
    return OK, "ai", f"{settings['provider']} {settings['model']}"


def ai_key_missing(settings: dict) -> bool:
    """True when the AI provider needs a key that is not set. Local servers like Ollama need none."""
    local = "localhost" in settings["base_url"] or "127.0.0.1" in settings["base_url"]
    return not local and not os.environ.get(settings["api_key_env"] or "")


def check_outreach(app) -> tuple[str, str, str]:
    settings = outreach.load_settings(app.config)
    on = []
    if settings["search"]:
        if not outreach.search_key(settings):
            return FAIL, "outreach", f"search is {settings['search']}, but {settings['search_key_env']} is not set"
        on.append(f"{settings['search']} search")
    if settings["ai"]:
        ai_settings = ai.load_settings(app.config)
        if ai_key_missing(ai_settings):
            return FAIL, "outreach", f"ai is on, but {ai_settings['api_key_env']} is not set"
        on.append("AI drafts")
    return OK, "outreach", ", ".join(on) or "drafts from the template, no search"


def check_referrals(app) -> tuple[str, str, str]:
    settings = referrals.load_settings(app.config)
    if settings["search"] and not outreach.search_key(settings):
        return FAIL, "referrals", f"search is {settings['search']}, but {settings['search_key_env']} is not set"
    connections_path = app.config.path(settings["connections"])
    people_path = app.config.path(settings["people"])
    connections = referrals.read_connections(connections_path)
    people = referrals.read_people(people_path)
    found = [f"{len(people)} in {people_path.name}"] if people else []
    if settings["search"]:
        found.append(f"{settings['search']} search")
    if not connections:
        how = f"no {connections_path.name}, get it from LinkedIn: Settings > Data privacy > Get a copy of your data"
        return WARN, "referrals", ", ".join([how, *found])
    companies = len({referrals.company_key(person.company) for person in connections})
    count = "1 connection" if len(connections) == 1 else f"{len(connections)} connections"
    at = "1 company" if companies == 1 else f"{companies} companies"
    return OK, "referrals", ", ".join([f"{count} at {at}", *found])


def check_tailor(app) -> tuple[str, str, str]:
    path = bank_path(app.config)
    if not path.exists():
        return WARN, "tailor", f"no {path.name}, run 'hirejutsu tailor --init' to start it from your resume"
    bank = load_bank(path)
    bullets = sum(len(entry.bullets) for entry in [*bank.work, *bank.projects])
    if not bullets:
        return WARN, "tailor", f"no bullets in {path.name} yet, add yours under work"
    jobs = "1 job" if len(bank.work) == 1 else f"{len(bank.work)} jobs"
    count = "1 bullet" if bullets == 1 else f"{bullets} bullets"
    return OK, "tailor", f"{jobs} and {count} in {path.name}"


def check_sites(app) -> tuple[str, str, str]:
    paused = http.Pauses(app.home / http.PAUSES_NAME).current()
    if not paused:
        return OK, "sites", "none has asked hirejutsu to slow down"
    until = ", ".join(f"{site} until {when.astimezone():%d %b %H:%M}" for site, when in paused.items())
    return WARN, "sites", f"left alone after asking hirejutsu to slow down: {until}"
