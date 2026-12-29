"""Settings: the settings people change most, saved in config.yaml without losing anything else in it."""

import math
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime

import yaml

from ...alerts import ALERTS_DEFAULTS
from ...config import CONFIG_NAME, Config, deep_merge, init_home, template
from ...daily import candidates, ranking_settings
from ...desktop import edit_file
from ...notify import channel_settings
from ...outreach import OUTREACH_DEFAULTS
from ...ranking import RANKING_DEFAULTS, preview
from ...referrals import REFERRALS_DEFAULTS
from ...resume import PROFILE_DEFAULTS, load_profile
from ...sources.base import SEARCH_DEFAULTS
from ...yamlfile import comments, update_file
from ..routes import ApiError, Request, route

# The defaults of each section the screen shows. Each notify channel has its own in notify.
DEFAULTS = {"profile": PROFILE_DEFAULTS, "search": SEARCH_DEFAULTS, "ranking": RANKING_DEFAULTS,
            "alerts": ALERTS_DEFAULTS, "outreach": OUTREACH_DEFAULTS, "referrals": REFERRALS_DEFAULTS}
# The name of an environment variable.
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass
class Field:
    """A setting on the screen: its key in the config, its label and what it holds.

    kind is text, list, number, whole for a whole number, choice, toggle, or secret for the name of the environment
    variable that holds a password or a token. blank lets a number be left empty. part is the heading the field is
    under in its group, like Email under Notifications. The hint is the comment above the key in the starter
    config, unless the field has its own.
    """

    key: str
    label: str
    kind: str = "text"
    low: float | None = None
    high: float | None = None
    blank: bool = False
    choices: tuple = ()
    part: str = ""
    hint: str = ""


class Mistake(Exception):
    """What is wrong with a value sent for a setting, to show next to its box."""


GROUPS = [
    ("What you are looking for", [
        Field("profile.titles", "Target titles", "list"),
        Field("profile.skills", "Extra skills", "list"),
        Field("profile.years", "Years of experience", "number", low=0, high=60, blank=True),
        Field("profile.locations", "Places", "list"),
        Field("ranking.remote_from", "Remote jobs open to", "list",
              hint="Places that include you, like India, APAC, Asia. Remote jobs open only to other places are "
                   "skipped. Empty keeps them all."),
        Field("ranking.languages", "Languages", "list"),
        Field("ranking.notice_days", "Notice period in days", "whole", low=0, high=365, blank=True,
              hint="Your notice period, to skip jobs that want people to join sooner, like \"immediate joiners "
                   "only\". Empty uses the notice period in Your details."),
    ]),
    ("Ranking and filters", [
        Field("ranking.top", "Picks a day", "whole", low=1, high=100),
        Field("ranking.per_company", "Picks from one company", "whole", low=1, high=100),
        Field("ranking.min_score", "Lowest score", "number", low=0, high=1),
        Field("search.max_age_days", "Newest jobs only, in days", "whole", low=1, high=365),
        Field("ranking.max_years_over", "Years asked above yours", "whole", low=0, high=60, blank=True),
        Field("ranking.location_mode", "Jobs outside your places", "choice", choices=("filter", "score")),
        Field("ranking.prefer_remote", "Prefer remote jobs", "toggle",
              hint="When remote is one of your places, give eligible remote jobs more location points than jobs "
                   "in your cities. City jobs stay eligible."),
        Field("ranking.skip_evergreen", "Skip postings that are not a real opening", "toggle"),
        Field("ranking.exclude_keywords", "Skip jobs that mention", "list"),
        Field("ranking.exclude_title_words", "Skip titles with", "list"),
        Field("ranking.exclude_companies", "Skip companies", "list"),
        Field("ranking.require_keywords", "Only jobs that mention", "list"),
        Field("ranking.min_salary", "Lowest salary a year", "number", low=0, blank=True),
        Field("ranking.salary_currency", "Salary currency",
              hint="Currency of the lowest salary, like INR or USD. Salaries in other currencies are kept."),
    ]),
    ("Fresh job alerts", [
        Field("alerts.min_score", "Lowest score for an alert", "number", low=0, high=1, blank=True,
              hint="Alert on new jobs that score at least this, from 0 to 1. Empty alerts on the jobs that would "
                   "make your daily picks."),
        Field("alerts.max_per_run", "Most alerts at once", "whole", low=1, high=100),
    ]),
    ("Notifications", [
        Field("notify.email.enabled", "Send the picks by email", "toggle", part="Email"),
        Field("notify.email.host", "Mail server", part="Email", hint="Like smtp.gmail.com."),
        Field("notify.email.security", "Security", "choice", choices=("starttls", "ssl", "none"), part="Email"),
        Field("notify.email.port", "Port", "whole", low=1, high=65535, blank=True, part="Email",
              hint="Empty uses the usual port for the security."),
        Field("notify.email.username", "User name", part="Email"),
        Field("notify.email.password_env", "Password variable", "secret", part="Email"),
        Field("notify.email.from", "From", part="Email"),
        Field("notify.email.to", "To", "list", part="Email"),
        Field("notify.email.attach", "Attach the report", "toggle", part="Email"),
        Field("notify.telegram.enabled", "Send the picks to Telegram", "toggle", part="Telegram"),
        Field("notify.telegram.bot_token_env", "Bot token variable", "secret", part="Telegram",
              hint="Holds the token of the bot you made with @BotFather."),
        Field("notify.telegram.chat_id", "Chat id", part="Telegram"),
        Field("notify.discord.enabled", "Send the picks to Discord", "toggle", part="Discord"),
        Field("notify.discord.webhook_url_env", "Webhook variable", "secret", part="Discord",
              hint="Holds the webhook URL from Server Settings > Integrations > Webhooks."),
        Field("notify.slack.enabled", "Send the picks to Slack", "toggle", part="Slack"),
        Field("notify.slack.webhook_url_env", "Webhook variable", "secret", part="Slack",
              hint="Holds the URL of an incoming webhook of your workspace."),
        Field("notify.ntfy.enabled", "Send the picks to ntfy", "toggle", part="ntfy"),
        Field("notify.ntfy.server", "Server", part="ntfy"),
        Field("notify.ntfy.topic", "Topic", part="ntfy"),
        Field("notify.ntfy.token_env", "Token variable", "secret", part="ntfy"),
    ]),
    ("Recruiter emails and referrals", [
        Field("outreach.pitch", "Your pitch"),
        Field("outreach.search", "Recruiter search", "choice", choices=("", "tavily")),
        Field("outreach.search_key_env", "Search key variable", "secret"),
        Field("outreach.ai", "Let the AI rewrite each email", "toggle"),
        Field("referrals.boost", "Boost for knowing someone", "number", low=0, high=1),
        Field("referrals.search", "Alumni search", "choice", choices=("", "tavily")),
        Field("referrals.search_key_env", "Search key variable", "secret"),
        Field("referrals.max_searches", "Most searches a run", "whole", low=0, high=100),
    ]),
]


@route("GET", "/api/settings")
def settings(request: Request) -> dict:
    """The settings of the Settings screen in their groups, each with its value as its box shows it."""
    config = starting_config(request.app)
    hints = comments(template())
    return {
        "file": str(request.app.home / CONFIG_NAME),
        "groups": [group(name, fields, config, hints) for name, fields in GROUPS],
    }


def submitted(request: Request) -> tuple[dict, dict]:
    """Validate edits the same way for preview and save."""
    sent = request.body.get("values")
    if not isinstance(sent, dict):
        raise ApiError("Send the settings to save")
    known = {field.key: field for _, fields in GROUPS for field in fields}
    for key in sent:
        if key not in known:
            raise ApiError(f"Unknown setting {key}")
    values, errors = {}, {}
    for key, value in sent.items():
        try:
            values[key] = parse(known[key], value)
        except Mistake as exc:
            errors[key] = str(exc)
    return values, errors


@route("POST", "/api/settings/preview")
def preview_settings(request: Request) -> dict:
    """Compare the current local ranking with the unsaved profile and filter changes."""
    values, errors = submitted(request)
    if errors:
        return {"errors": errors}
    changes = {}
    for key, value in values.items():
        section, name = key.split(".", 1)
        if section in ("profile", "ranking", "search"):
            changes.setdefault(section, {})[name] = value
    now = datetime.now().astimezone()
    jobs = candidates(request.app.store, now)
    if not jobs:
        return {"available": 0}
    config = starting_config(request.app)
    proposed = Config(deep_merge(config.data, changes), config.home)
    profile = load_profile(config)
    proposed_profile = load_profile(proposed) if "profile" in changes else profile
    return preview(jobs, now, profile, ranking_settings(config), proposed_profile, ranking_settings(proposed))


@route("POST", "/api/settings")
def save(request: Request) -> dict:
    """Save valid changes together or return errors by key."""
    values, errors = submitted(request)
    if errors:
        return {"errors": errors}
    config = starting_config(request.app)
    changes = {tuple(key.split(".")): value for key, value in values.items() if value != current(config, key)}
    init_home(request.app.home)
    update_file(request.app.home / CONFIG_NAME, changes)
    return {"saved": [".".join(path) for path in changes]}


@route("POST", "/api/settings/open")
def open_config(request: Request) -> dict:
    """Open config.yaml in your editor, starting it from the starter config when the data folder has none."""
    init_home(request.app.home)
    # The editor keeps the call waiting until you close it, so it waits on a thread of its own.
    threading.Thread(target=edit_file, args=(request.app.home / CONFIG_NAME,), daemon=True).start()
    return {}


def parse(field: Field, sent):
    """The value of a setting from what its box sent: true or false for a toggle, and text for the others."""
    if field.kind == "toggle":
        if not isinstance(sent, bool):
            raise Mistake("Choose on or off")
        return sent
    if not isinstance(sent, str):
        raise Mistake("Send it as text")
    text = sent.strip()
    if field.kind == "list":
        return [item.strip() for item in text.split(",") if item.strip()]
    if field.kind in ("number", "whole"):
        return number(field, text)
    if field.kind == "choice" and text not in field.choices:
        names = [choice or "off" for choice in field.choices]
        raise Mistake(f"Choose {', '.join(names[:-1])} or {names[-1]}")
    if field.kind == "secret" and text and not VARIABLE.fullmatch(text):
        raise Mistake("Use letters, digits and _ only, like HIREJUTSU_SMTP_PASSWORD")
    return text


def number(field: Field, text: str):
    """The number in the text of a box, within what the setting takes. Empty is None where that is allowed."""
    if not text and field.blank:
        return None
    low = -math.inf if field.low is None else field.low
    high = math.inf if field.high is None else field.high
    for kind in (int,) if field.kind == "whole" else (int, float):
        try:
            value = kind(text)
        except ValueError:
            continue
        if math.isfinite(value) and low <= value <= high:
            return value
    raise Mistake(wanted(field))


def wanted(field: Field) -> str:
    """What a number setting takes, like "Enter a whole number from 1 to 100"."""
    kind = "a whole number" if field.kind == "whole" else "a number"
    if field.high is not None:
        kind += f" from {field.low:g} to {field.high:g}"
    elif field.low is not None:
        kind += f" of {field.low:g} or more"
    return f"Enter {kind}, or leave it empty" if field.blank else f"Enter {kind}"


def group(name: str, fields: list[Field], config: Config, hints: dict) -> dict:
    """A group of settings as the screen gets it. A group with secrets says how they are kept."""
    secrets = any(field.kind == "secret" for field in fields)
    return {"name": name, "hint": secrets_hint() if secrets else "",
            "fields": [shown(field, config, hints) for field in fields]}


def starting_config(app) -> Config:
    """The config, or for a data folder without one, the starter config that saving starts from."""
    if (app.home / CONFIG_NAME).exists():
        return app.config
    return Config(yaml.safe_load(template()), app.home)


def current(config: Config, key: str):
    """A setting as hirejutsu reads it: from the config, or its default."""
    section, *path = key.split(".")
    if section == "notify":
        values, path = channel_settings(config, path[0]), path[1:]
    else:
        values = config.section(section, DEFAULTS[section])
    for part in path:
        values = values.get(part) if isinstance(values, dict) else None
    return values


def shown(field: Field, config: Config, hints: dict) -> dict:
    """A field as the screen gets it, with its value as the text in its box, or true or false for a toggle."""
    value = current(config, field.key)
    found = {"key": field.key, "label": field.label, "kind": field.kind, "hint": field.hint or hints.get(field.key, ""),
             "value": bool(value) if field.kind == "toggle" else as_text(value)}
    if field.choices:
        # Each choice and its name in the list. Empty is off, as for a search.
        found["choices"] = [[choice, choice or "off"] for choice in field.choices]
    if field.part:
        found["part"] = field.part
    if field.kind == "secret":
        found["status"] = secret_status(config, field.key, value)
    return found


def as_text(value) -> str:
    """A setting as the text of its box: a list as a, b, c, and nothing for none."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def secret_status(config: Config, key: str, variable) -> str:
    """Whether the secret an environment variable should hold is there, never the secret: set, missing, none when
    no variable is named, or config when the secret is written in config.yaml itself, which notify takes too."""
    section, *path = key.split(".")
    if section == "notify" and channel_settings(config, path[0]).get(path[1].removesuffix("_env")):
        return "config"
    if not variable:
        return "none"
    return "set" if os.environ.get(str(variable)) else "missing"


def secrets_hint() -> str:
    """How secrets are kept and set, for a group that has some."""
    how = "run setx NAME value in a terminal" if os.name == "nt" else "add export NAME=value to your shell profile"
    return (f"Passwords, tokens and keys are kept in environment variables, not in config.yaml. To set one, {how}, "
            "then open the app again.")
