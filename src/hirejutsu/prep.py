"""Interview prep packs: what a job asks, what shows you have it and what to get ready, from what is saved."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from importlib import resources
from pathlib import Path

from . import tailor
from .bank import Bank, Bullet, Role
from .fit import PART_WEIGHTS, Fit
from .followups import NO_REPLY
from .learning import APPLIED
from .models import Job
from .outreach import EMAILED
from .referrals import ASKED, Referrer, same_company
from .resume import spellings
from .store import Store

# Most bullets shown for one skill, the ones that fit the job best.
MAX_BULLETS = 3
# A story to prepare for each skill your bullets show, at most MOST_STORIES, and for skills only your
# resume shows when there are fewer than FEWEST_STORIES.
FEWEST_STORIES, MOST_STORIES = 3, 5
# The plain groups of topics to revise, each with the headings of the built-in skill list whose skills go in
# it. Skills under other headings, and your own skills that the list lacks, go in Other.
TOPICS = {
    "Languages": ("Programming languages",),
    "Frameworks and tools": (
        "Web front end", "Websites and online stores", "Backend", "Mobile, desktop and games",
        "Data engineering and analytics", "Machine learning and AI", "Developer tools and collaboration",
        "Embedded, hardware and engineering tools",
    ),
    "Data stores": ("Databases",),
    "Cloud and infrastructure": ("Cloud", "DevOps and infrastructure"),
    "Practices": (
        "Testing and quality", "Security", "Software engineering practice", "Product and project management",
    ),
}
OTHER_TOPICS = "Other"
SYSTEM_DESIGN = "System Design"
# Words of a job post that talk about scale, architecture or distributed systems, which make system design
# a topic. A distributed team and information architecture are about something else.
DESIGN_WORDS = re.compile(
    r"\b(?:at scale|(?:large|high|massive|web|internet)[- ]scale|scalab(?:le|ility)"
    r"|(?<!information )architect(?:ure|ures|ing|ed)|distributed (?:systems?|computing|services|databases?))\b",
    re.IGNORECASE,
)
# Title words of an engineering role, where releases and on-call are worth asking about.
ENGINEERING = re.compile(r"\b(?:engineer\w*|developers?|programmers?|architects?|sre|sde|swe|devops)\b", re.IGNORECASE)


@dataclass
class Evidence:
    """A skill the job asks for, the part of the post it is in, and what shows you have it."""

    skill: str
    part: str
    # Your bullets that show the skill, each with the job or project it is under.
    bullets: list[tuple[str, str]] = field(default_factory=list)
    # The line of your resume that shows the skill, kept only when no bullet does.
    line: str = ""


def evidence(job: Job, asked: list[tuple[str, str]], fit: Fit, bank: Bank) -> list[Evidence]:
    """Each skill the job asks for, with its part as fit.job_skills gives them, and your bullets that show it.

    The bullets that fit the job best come first, at most MAX_BULLETS. A skill that no bullet shows gets the
    line of the resume in fit that shows it, if any.
    """
    want = tailor.wanted(job, bank)
    # Of the bullets that fit as well, the one from the newer job comes first.
    ranked = sorted(_bullets(bank), key=lambda item: tailor.fit(item[0], want), reverse=True)
    lines = dict(fit.shown)
    found = []
    for skill, part in asked:
        spelled = spellings(skill)
        bullets = [(bullet.text, where) for bullet, where in ranked if tailor.shows(_text(bullet), spelled)]
        found.append(Evidence(skill, part, bullets[:MAX_BULLETS], "" if bullets else lines.get(skill, "")))
    return found


def gaps(found: list[Evidence]) -> list[Evidence]:
    """The skills the job asks for that neither your bullets nor your resume show."""
    return [item for item in found if not item.bullets and not item.line]


def stories(found: list[Evidence]) -> list[tuple[str, str]]:
    """The skills to prepare a short story for, each with the bullet or resume line to build it on.

    Skills your bullets show come first, required ones before the rest and then those with more bullets. Skills
    only your resume shows fill up to FEWEST_STORIES. Each story is built on a bullet that no story before it
    uses, when the skill has one.
    """
    strong = sorted((item for item in found if item.bullets),
                    key=lambda item: (PART_WEIGHTS[item.part], len(item.bullets)), reverse=True)[:MOST_STORIES]
    weak = [item for item in found if item.line][:max(0, FEWEST_STORIES - len(strong))]
    picked, used = [], set()
    for item in strong + weak:
        lines = [text for text, _ in item.bullets] or [item.line]
        line = next((text for text in lines if text not in used), lines[0])
        used.add(line)
        picked.append((item.skill, line))
    return picked


def topics(job: Job, asked: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The skills the job names in plain groups to revise, like Languages and Data stores, in the order of TOPICS.

    System Design is one of them when the job talks about scale, architecture or distributed systems.
    """
    names = [skill for skill, _ in asked]
    if SYSTEM_DESIGN not in names and DESIGN_WORDS.search(f"{job.title}\n{job.description}"):
        names.append(SYSTEM_DESIGN)
    groups: dict[str, list[str]] = {}
    for skill in names:
        heading = headings().get(skill, "")
        group = next((name for name, under in TOPICS.items() if heading in under), OTHER_TOPICS)
        groups.setdefault(group, []).append(skill)
    return {group: groups[group] for group in [*TOPICS, OTHER_TOPICS] if group in groups}


@cache
def headings() -> dict[str, str]:
    """The heading each skill of the built-in list is under in skills.txt, by the skill's main name."""
    text = resources.files("hirejutsu").joinpath("data", "skills.txt").read_text(encoding="utf-8")
    found, heading = {}, ""
    for line in text.splitlines():
        if line.startswith("#"):
            heading = line.lstrip("# ").strip()
        elif line.strip():
            found[line.split("|")[0].strip().lstrip("!")] = heading
    return found


def questions(job: Job) -> list[str]:
    """Questions to ask them: the team, success in the first months, releases for engineering roles, next steps."""
    asked = [
        "What is the team working on, and what would I work on first?",
        "How would you measure success in this role after the first three months?",
    ]
    if ENGINEERING.search(job.title):
        asked.append("How does the team release changes, and how does on-call work?")
    return asked + ["What are the next steps, and when can I expect to hear back?"]


def company_jobs(store: Store, job: Job) -> list[tuple[Job, list]]:
    """The jobs at the job's company that have a history, this one too, each with its history from Store.history."""
    found = []
    for job_id, history in store.histories().items():
        other = job if job_id == job.id else store.get_job(job_id)
        if other is job or same_company(other.company, job.company):
            found.append((other, history))
    return found


def applications(jobs: list[tuple[Job, list]], job: Job) -> list[str]:
    """Your other applications among the company's jobs, each with how it went."""
    found = []
    for other, history in jobs:
        went = _went(history)
        if other.id != job.id and went:
            found.append(f"{_named(other)}: {', '.join(went)}")
    return found


def known_people(jobs: list[tuple[Job, list]], people: list[Referrer], job: Job) -> list[tuple[Referrer, str]]:
    """The people you know at the company, each with when you asked them for a referral, or that you did not.

    An ask about this job counts before one about another job there, and a later ask before an earlier one.
    """
    notes = sorted(((at, note, other) for other, history in jobs for _, at, note in history),
                   key=lambda item: (item[2].id == job.id, item[0]))
    asked = {}
    for at, note, other in notes:
        found = ASKED.fullmatch(note)
        if found:
            about = "" if other.id == job.id else f" for {_named(other)}"
            asked[found.group(1).lower()] = f"asked for a referral on {_day(at)}{about}"
    return [(person, asked.get(person.name.lower(), "not asked yet")) for person in people]


def recruiter_emails(jobs: list[tuple[Job, list]], job: Job) -> list[str]:
    """Who you emailed at the company and when, like "jobs@acme.com on 2026-11-05", oldest first."""
    found = []
    for other, history in jobs:
        for _, at, note in history:
            if note.startswith(EMAILED):
                about = "" if other.id == job.id else f" about {_named(other)}"
                found.append((at, f"{note[len(EMAILED):]} on {_day(at)}{about}"))
    return [text for _, text in sorted(found, key=lambda item: item[0])]


def applied_on(history: list) -> datetime | None:
    """When you last marked the job applied, from Store.history, or None if you never did."""
    return next((at for status, at, _ in reversed(history) if status == "applied"), None)


def sent_resume(folder: Path, job: Job, applied: datetime | None, fit: Fit, versions: bool) -> str:
    """The resume you most likely sent, as a name to show.

    That is the newest one tailored for the company by the day you applied, or else the resume in fit, the
    version that fits the job best.
    """
    company = re.sub(r"[^\w-]+", "_", job.company).strip("_")
    # The names tailor.save gives, like Asha_Rao_Resume_Acme_2026-11-12_2.docx.
    named = re.compile(rf"(?:.+_)?Resume_{re.escape(company)}_(\d{{4}}-\d\d-\d\d)(?:_(\d+))?\.docx")
    made = []
    for path in folder.glob("*.docx"):
        found = named.fullmatch(path.name)
        if company and found and (applied is None or found.group(1) <= _day(applied)):
            made.append((found.group(1), int(found.group(2) or 1), path.name))
    if made:
        return f"{max(made)[2]} in the tailored folder"
    return f"{fit.path.name}, the version that fits this job best" if versions else fit.path.name


def checklist(job: Job, resume: str, links: list[str]) -> list[str]:
    """What to get ready: the resume you sent, the job and your own links, and the time and place to confirm."""
    return [
        f"Have the resume you sent at hand: {resume}",
        "Links to have ready: " + ", ".join([job.url, *links]),
        "Confirm the time, the time zone and the place or video link, and who you will meet",
    ]


def _named(job: Job) -> str:
    return f"{job.title} (id {job.id})"


def _went(history: list) -> list[str]:
    """How an application went, like ["applied on 2026-10-01", "rejected on 2026-10-20"]. Empty for no application."""
    steps = []
    for status, at, note in history:
        if status in APPLIED:
            steps.append(f"{status} on {_day(at)}")
        elif NO_REPLY.fullmatch(note):
            steps.append(note.lower())
    return steps


def _day(at: datetime) -> str:
    """A stored time as the date in your time zone, like 2026-11-03."""
    return at.astimezone().date().isoformat()


def _bullets(bank: Bank) -> list[tuple[Bullet, str]]:
    """Every bullet of your jobs, newest job first, then of your projects, each with where it is from."""
    found = [(bullet, _role(role)) for role in tailor.by_date(bank.work) for bullet in role.bullets]
    return found + [(bullet, project.name) for project in bank.projects for bullet in project.bullets]


def _role(role: Role) -> str:
    return f"{role.title} at {role.company}" if role.company else role.title


def _text(bullet: Bullet) -> str:
    """A bullet's text and tags, to match against a skill. Tags are never shown."""
    return " ".join([bullet.text, *bullet.tags])
