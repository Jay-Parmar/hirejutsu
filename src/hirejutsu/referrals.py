"""Who you know at the companies of your picks, and asking them for a referral. Nothing here sends anything."""

import csv
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from html import escape
from importlib import resources
from pathlib import Path
from string import Template

import yaml

from .applicant import text
from .config import Config
from .errors import ConfigError, HirejutsuError
from .models import Job, Match
from .outreach import SEARCH_APIS, fit_line, mailto, role
from .report import source_label, web_link
from .store import Store

log = logging.getLogger(__name__)

REFERRALS_DEFAULTS = {
    "connections": "Connections.csv",
    "people": "people.yaml",
    "boost": 0.1,
    "search": "",
    "search_key_env": "TAVILY_API_KEY",
    "max_searches": 5,
}
# Words that say what kind of company it is rather than which one, so "Razorpay Software Private
# Limited" is the same company as "Razorpay".
FILLER_WORDS = {
    "pvt", "private", "ltd", "limited", "inc", "incorporated", "llc", "llp", "plc", "corp", "corporation",
    "co", "company", "gmbh", "ag", "pte", "pty", "the", "and", "com", "technologies", "technology", "software",
    "labs", "india", "solutions", "services", "systems",
}
BRACKETS = re.compile(r"\([^)]*\)")
CONNECTION = "LinkedIn connection"
PEOPLE_FIELDS = ("name", "company", "position", "link", "email", "how")
# The note on a job that says you asked someone for a referral, as asked_note writes it.
ASKED = re.compile(r"Asked (.+) for a referral")


@dataclass
class Referrer:
    """Someone at a company who could refer you there."""

    name: str
    company: str
    position: str = ""
    link: str = ""
    email: str = ""
    # How you know them, like "worked together at Acme".
    how: str = ""
    # For someone found by the search, the first line of their message.
    opener: str = ""


@dataclass
class Ask:
    """A message asking someone to refer you for a pick."""

    person: Referrer
    text: str


@dataclass
class Lead:
    """A pick, the people you could ask to refer you there and the names of those you asked already."""

    match: Match
    asks: list[Ask]
    asked: list[str] = field(default_factory=list)
    number: int | None = None


def read_connections(path: Path) -> list[Referrer]:
    """Your connections from LinkedIn's Connections.csv export, leaving out those without a company."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    # The export starts with a few lines of notes before the header.
    start = next((number for number, line in enumerate(lines) if line.startswith("First Name,")), len(lines))
    people = []
    for row in csv.DictReader(lines[start:]):
        cells = {key: (value or "").strip() for key, value in row.items() if key}
        name = f"{cells.get('First Name', '')} {cells.get('Last Name', '')}".strip()
        if name and cells.get("Company"):
            people.append(Referrer(name, cells["Company"], cells.get("Position", ""), cells.get("URL", ""),
                                   cells.get("Email Address", ""), CONNECTION))
    return people


def read_people(path: Path) -> list[Referrer]:
    """The people in people.yaml, for anyone who is not a LinkedIn connection. No file means nobody."""
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, list):
        raise ConfigError(f"{path} must be a list of people, each with a name and company")
    people = []
    for entry in data:
        values = {key: text(value) for key, value in entry.items()} if isinstance(entry, dict) else {}
        unknown = [key for key in values if key not in PEOPLE_FIELDS]
        if unknown:
            raise ConfigError(f"Unknown setting '{unknown[0]}' in {path}. Use {', '.join(PEOPLE_FIELDS)}.")
        if not values.get("name") or not values.get("company"):
            raise ConfigError(f"Each person in {path} needs a name and company")
        people.append(Referrer(**values))
    return people


def company_words(name: str) -> list[str]:
    """The words that tell a company apart, in lower case, without accents, punctuation, brackets or filler."""
    plain = unicodedata.normalize("NFKD", BRACKETS.sub(" ", name)).encode("ascii", "ignore").decode()
    return [word for word in re.findall(r"[a-z0-9]+", plain.lower()) if word not in FILLER_WORDS]


def company_key(name: str) -> str:
    """The company name to compare, like "microsoft" for "Microsoft India (R&D) Pvt. Ltd."."""
    return "".join(company_words(name))


def same_company(one: str, other: str) -> bool:
    """True when two names are the same company. Whole names are compared, so Meta is not Metamorphic."""
    key = company_key(one)
    return bool(key) and key == company_key(other)


class Network:
    """The people you know, by company, and how much knowing someone there adds to a job's score."""

    def __init__(self, people: list[Referrer], boost: float = 0.0):
        self.boost = boost
        self.companies: dict[str, list[Referrer]] = {}
        for person in people:
            key = company_key(person.company)
            # Someone in people.yaml can be a connection too. The first one listed is kept.
            if key and person.name.lower() not in {other.name.lower() for other in self.companies.get(key, [])}:
                self.companies.setdefault(key, []).append(person)

    def __bool__(self) -> bool:
        return bool(self.companies)

    def at(self, company: str) -> list[Referrer]:
        """The people you know at the company."""
        return self.companies.get(company_key(company), [])

    def rerank(self, matches: list[Match]) -> list[Match]:
        """The matches best first, after jobs where you know someone get the boost."""
        return sorted((self._boosted(match) for match in matches), key=lambda match: match.score, reverse=True)

    def _boosted(self, match: Match) -> Match:
        people = self.at(match.job.company)
        if not people:
            return match
        score = min(1.0, match.score + self.boost)
        return Match(match.job, round(score, 3), [known_reason(people), *match.reasons])


def known_reason(people: list[Referrer]) -> str:
    """Like "You know Priya Sharma (SDE 2) here", or "You know 3 people here"."""
    if len(people) > 1:
        return f"You know {len(people)} people here"
    person = people[0]
    return f"You know {person.name} ({person.position}) here" if person.position else f"You know {person.name} here"


def load_settings(config: Config) -> dict:
    settings = config.section("referrals", REFERRALS_DEFAULTS)
    if settings["search"] and settings["search"] not in SEARCH_APIS:
        raise HirejutsuError(f"Unknown referrals.search '{settings['search']}'. Use tavily, or leave it empty.")
    return settings


def load_network(config: Config, strict: bool = True) -> Network:
    """Everyone in people.yaml, then your connections in Connections.csv. Missing files mean nobody."""
    # Not load_settings: the daily picks have no use for the search settings.
    settings = config.section("referrals", REFERRALS_DEFAULTS)
    try:
        people = read_people(config.path(settings["people"]))
    except ConfigError as exc:
        if strict:
            raise
        # The daily picks must not fail over a mistake in people.yaml.
        log.warning("Picking jobs without %s: %s", settings["people"], exc)
        people = []
    return Network(people + read_connections(config.path(settings["connections"])), settings["boost"])


def message(match: Match, person: Referrer, years: float | None, name: str) -> str:
    """A short note asking person to refer you for the pick, to paste into LinkedIn or an email."""
    job = match.job
    lines = [
        person.opener or "I hope you are doing well.",
        f"I would like to apply for the {role(job)} at {job.company} ({job.url}).",
        fit_line(match, years),
        "Would you be open to referring me? I would be happy to send you my resume.",
    ]
    body = "\n".join(line for line in lines if line)
    sign_off = f"Thanks,\n{name}" if name else "Thanks,"
    return f"Hi {person.name.split()[0]},\n\n{body}\n\n{sign_off}"


def subject(job: Job) -> str:
    return f"Referral for the {role(job)} at {job.company}"


def asked_note(name: str) -> str:
    return f"Asked {name} for a referral"


def asked_names(store: Store, job_id: int) -> list[str]:
    """Names from referral notes, even if a contact is no longer in the network."""
    notes = (ASKED.fullmatch(note) for _, _, note in store.history(job_id))
    return list(dict.fromkeys(found.group(1) for found in notes if found))


def asked(store: Store, job_id: int) -> set[str]:
    """The names, in lower case, of the people you asked for a referral for the job."""
    return {name.lower() for name in asked_names(store, job_id)}


def picks_for_asks(store: Store, matches: list[Match], limit: int | None = None) -> list[Lead]:
    """Keep closed picks only for their referral history."""
    leads = []
    active = [match.job.id for match in matches if match.job.closed_at is None]
    selected = set(active[:limit] if limit else active)
    for number, match in enumerate(matches, start=1):
        if match.job.id in selected:
            leads.append(Lead(match, [], number=number))
        elif match.job.closed_at is not None:
            names = asked_names(store, match.job.id)
            if names:
                leads.append(Lead(match, [], names, number))
    return leads


def draft_asks(store: Store, leads: list[Lead], network: Network, found: dict, years: float | None, name: str) -> None:
    """Draft messages for open roles, skipping anyone already asked."""
    for lead in leads:
        job = lead.match.job
        if job.closed_at is not None:
            continue
        known = network.at(job.company)
        names = {person.name.lower() for person in known}
        others = found.get(company_key(job.company), [])
        done = asked(store, job.id)
        for person in known + [person for person in others if person.name.lower() not in names]:
            if person.name.lower() in done:
                lead.asked.append(person.name)
            else:
                lead.asks.append(Ask(person, message(lead.match, person, years, name)))


def asked_command(job: Job, person: Referrer) -> str:
    return f'hirejutsu referrals asked {job.id} "{person.name}"'


def who(person: Referrer) -> str:
    return f"{person.name}, {person.position}" if person.position else person.name


def markdown(leads: list[Lead], day: date) -> str:
    lines = [f"# Referrals for {day.isoformat()}", ""]
    for number, lead in enumerate(leads, start=1):
        job = lead.match.job
        lines += [f"## {lead.number or number}. {job.title} at {job.company}",
                  f"{job.url} | via {source_label(job.source)} | id {job.id}", ""]
        if job.closed_at is not None:
            lines += ["Closed.", ""]
        if not lead.asks and not lead.asked:
            lines += ["Nobody you know here.", ""]
        for ask in lead.asks:
            person = ask.person
            facts = [person.how, f"[Profile]({person.link})" if person.link else "", person.email]
            lines.append(f"### {who(person)}")
            if any(facts):
                lines.append(" | ".join(fact for fact in facts if fact))
            lines += ["", "```", ask.text, "```", ""]
            if person.email:
                lines += [f"[Write email]({mailto(person.email, subject(job), ask.text)})", ""]
            lines += [f"After asking: `{asked_command(job, person)}`", ""]
        if lead.asked:
            lines += [f"Asked already: {', '.join(lead.asked)}", ""]
    return "\n".join(lines)


def save_pages(leads: list[Lead], config: Config, day: date) -> list[Path]:
    """Write the asks to referrals-YYYY-MM-DD.md and .html in the reports folder. Returns the files."""
    folder = config.reports_dir
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for suffix, render in (("md", markdown), ("html", html_page)):
        path = folder / f"referrals-{day.isoformat()}.{suffix}"
        path.write_text(render(leads, day), encoding="utf-8")
        paths.append(path)
    return paths


def html_page(leads: list[Lead], day: date) -> str:
    """The referral asks as one HTML file that loads nothing from the internet."""
    page = Template(resources.files("hirejutsu").joinpath("data", "referrals.html").read_text(encoding="utf-8"))
    return page.substitute(
        title=f"Referrals for {day.isoformat()}",
        heading=f"Referrals for {day:%A}, {day.day} {day:%B %Y}",
        count=people_to_ask(sum(len(lead.asks) for lead in leads)),
        jobs="\n".join(_lead_html(number, lead) for number, lead in enumerate(leads, start=1)),
    )


def people_to_ask(count: int) -> str:
    if not count:
        return "Nobody to ask yet"
    return "1 person to ask" if count == 1 else f"{count} people to ask"


def _lead_html(number: int, lead: Lead) -> str:
    job = lead.match.job
    people = [_ask_html(job, ask) for ask in lead.asks]
    if lead.asked:
        people.append(f'<p class="asked">Asked already: {escape(", ".join(lead.asked))}</p>')
    shown = "\n".join(people) or '<p class="nobody">Nobody you know here.</p>'
    return f"""<li class="job">
<div class="rank">{lead.number or number}</div>
<div>
<h2><a href="{escape(web_link(job.url))}" target="_blank" rel="noopener noreferrer">{escape(job.title)}</a></h2>
<p class="company">{escape(job.company)}{" (closed)" if job.closed_at is not None else ""}</p>
<p class="facts"><span>via {escape(source_label(job.source))}</span><span>id {job.id}</span></p>
{shown}
</div>
</li>"""


def _ask_html(job: Job, ask: Ask) -> str:
    """A person linked to their profile, their message and, when there is an address, a link that writes the email."""
    person = ask.person
    name = escape(person.name)
    if person.link:
        name = f'<a href="{escape(web_link(person.link))}" target="_blank" rel="noopener noreferrer">{name}</a>'
    position = f", {escape(person.position)}" if person.position else ""
    how = f'\n<p class="how">{escape(person.how)}</p>' if person.how else ""
    draft = escape(ask.text)
    email = ""
    if person.email:
        email = f'\n<a class="open" href="{escape(mailto(person.email, subject(job), ask.text))}">Write email</a>'
    command = escape(asked_command(job, person))
    return f"""<div class="person">
<h3>{name}{position}</h3>{how}
<pre class="draft">{draft}</pre>
<p class="actions"><button type="button" data-copy="{draft}">Copy message</button>{email}
<span class="command"><code>{command}</code><button type="button" data-copy="{command}">Copy</button></span></p>
</div>"""
