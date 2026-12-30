"""Measure supported destinations and the remaining manual work."""

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import urlsplit

from . import agent_state, applications
from .agent_common import AgentError
from .app import App
from .models import Job
from .sources import available

LIMIT = 8
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
OUTCOMES = {"ready_for_review", "needs_input", "needs_user", "blocked"}


def public_host(url: str) -> str | None:
    """Keep plain web hostnames only. Never return input on a parse failure."""
    if re.search(r"[\s\x00-\x1f\x7f\\]", url):
        return None
    try:
        link = urlsplit(url)
        if link.scheme not in ("https", "http") or link.username is not None or link.port is not None:
            return None
    except ValueError:
        return None
    host = link.hostname or ""
    if len(host) > 96 or not HOST.fullmatch(host):
        return None
    if host.endswith((".internal", ".local", ".lan", ".localhost", ".home", ".arpa")):
        return None
    return host


def coverage(app: App, args) -> dict:
    if args.days > 365:
        raise AgentError("invalid_days")
    return recent(app, args.days)


def recent(app: App, days: int) -> dict:
    today = date.today()
    since = today - timedelta(days=days - 1)
    rows = app.store.conn.execute(
        """
        SELECT jobs.id, source, external_id, title, company, url, plan, result
        FROM picks JOIN jobs ON jobs.id = picks.job_id
        LEFT JOIN application_plans ON application_plans.job_id = jobs.id
        WHERE day BETWEEN ? AND ?
        """,
        (since.isoformat(), today.isoformat()),
    )
    known = available()
    sources = defaultdict(Counter)
    portals = Counter()
    hosts = Counter()
    outcomes = defaultdict(Counter)
    total = 0
    assisted = 0
    for row in rows:
        total += 1
        job = Job(row["source"], row["external_id"], row["title"], row["company"], row["url"], id=row["id"])
        target = applications.job_target(app, job)
        _, stage = agent_state.initial_stage(job, target)
        if stage == "assisted":
            assisted += 1
            if job.source in known:
                sources[job.source]["assisted"] += 1
            continue
        if job.source in known:
            sources[job.source]["supported" if target else "manual"] += 1
        if target:
            portal, url = target
            portals[portal] += 1
            if row["result"]:
                plan = json.loads(row["plan"])
                if plan.get("portal") != portal or plan.get("url") != url:
                    continue
                status = json.loads(row["result"]).get("status")
                if status in OUTCOMES:
                    outcomes[portal][status] += 1
        elif host := public_host(job.url):
            hosts[host] += 1

    manual = total - portals.total() - assisted
    result = {"days": days, "picks": total, "supported": portals.total(), "manual": manual}
    if assisted:
        result["assisted"] = assisted
    if portals:
        result["portals"] = dict(sorted(portals.items()))
    if outcomes:
        result["outcomes"] = dict(sorted(outcomes.items()))
    top = sorted(sources, key=lambda key: (-sources[key].total(), key))[:LIMIT]
    if top:
        result["sources"] = {key: sources[key] for key in top}
    if other := total - sum(sources[key].total() for key in top):
        result["other_sources"] = other
    backlog = sorted(hosts, key=lambda host: (-hosts[host], host))[:LIMIT]
    if backlog:
        result["manual_hosts"] = {host: hosts[host] for host in backlog}
    if other := manual - sum(hosts[host] for host in backlog):
        result["other_manual"] = other
    return result
