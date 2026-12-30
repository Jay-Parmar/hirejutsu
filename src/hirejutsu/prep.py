"""Interview prep packs: what a job asks, what shows you have it and what to get ready, from what is saved."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cache
from html import escape
from importlib import resources
from itertools import count
from pathlib import Path
from string import Template

from . import tailor
from .bank import Bank, Bullet, Role
from .config import Config
from .direct import reason_html
from .fit import OTHER, PART_WEIGHTS, REQUIRED, Fit
from .followups import NO_REPLY
from .models import Job
from .outreach import EMAILED
from .practice import Practice
from .referrals import ASKED, Referrer, same_company, who
from .report import web_link
from .resume import spellings
from .store import APPLIED, Store, current_attempt

PREP_DEFAULTS = {"auto": True}
# Most bullets shown for one skill, the ones that fit the job best.
MAX_BULLETS = 3
# Stories to prepare: at most MOST_STORIES built on your bullets, and some built on lines of your resume
# when there are fewer than FEWEST_STORIES.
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
ENGINEERING = re.compile(
    r"\b(?:engineer\w*|developers?|programmers?|architects?|sre|sde|sdet|swe|devops|tech(?:nical)? lead"
    r"|member of technical staff|mts)\b",
    re.IGNORECASE,
)
# The line of a saved pack that gives the job's id, as _job_lines writes it.
SAVED_ID = re.compile(r"\| id (\d+)\b")
# What the evidence part says when it has no skill to list.
NO_SKILLS = "No skills found in the job."
NOTHING_SHOWN = "Nothing on your resume shows what they ask. See Gaps."


@dataclass
class Evidence:
    """A skill the job asks for, the part of the post it is in, and what shows you have it."""

    skill: str
    part: str
    # Your bullets that show the skill, each with the job or project it is under.
    bullets: list[tuple[str, str]] = field(default_factory=list)
    # The line of your resume or bank that shows the skill, kept only when no bullet does.
    line: str = ""


@dataclass
class Pack:
    """An interview prep pack for one job, its parts in the order they are written."""

    job: Job
    # The job's statuses and your notes, from Store.history.
    history: list
    evidence: list[Evidence]
    # The stories to prepare, each as the skills it shows and the bullet or resume line to build it on.
    stories: list[tuple[str, str]]
    topics: dict[str, list[str]]
    # The years the job asks against yours, like "Years: the job asks 5+, you have 6".
    years: str
    applications: list[str]
    # The people you know at the company, each with whether you asked them for a referral.
    people: list[tuple[Referrer, str]]
    emails: list[str]
    careers: str
    questions: list[str]
    checklist: list[str]
    practice: Practice | None = None


def evidence(job: Job, asked: list[tuple[str, str]], fit: Fit, bank: Bank) -> list[Evidence]:
    """Each skill the job asks for, with its part as fit.job_skills gives them, and your bullets that show it.

    The bullets that fit the job best come first, at most MAX_BULLETS. A skill that no bullet shows gets the
    line of the resume in fit that shows it, or else the skills or summary line of your bank that names it.
    """
    want = tailor.wanted(job, bank)
    # Of the bullets that fit as well, the one from the newer job comes first.
    ranked = sorted(_bullets(bank), key=lambda item: tailor.fit(item[0], want), reverse=True)
    lines = dict(fit.shown)
    listed = _listed(bank)
    found = []
    for skill, part in asked:
        spelled = spellings(skill)
        bullets = [(bullet.text, where) for bullet, where in ranked if tailor.shows(_text(bullet), spelled)]
        line = lines.get(skill) or next((text for text in listed if tailor.shows(text, spelled)), "")
        found.append(Evidence(skill, part, bullets[:MAX_BULLETS], "" if bullets else line))
    return found


def shown(found: list[Evidence]) -> list[Evidence]:
    """The skills the job asks for that your bullets or your resume show."""
    return [item for item in found if item.bullets or item.line]


def gaps(found: list[Evidence]) -> list[Evidence]:
    """The skills the job asks for that neither your bullets nor your resume show."""
    return [item for item in found if not item.bullets and not item.line]


def stories(found: list[Evidence]) -> list[tuple[str, str]]:
    """The short stories to prepare, each as the skills it shows and the bullet or resume line to build it on.

    Skills your bullets show come first, required ones before the rest and then those with more bullets. Each
    takes a bullet that no story uses yet, or else shares the story of its best bullet. Skills only your
    resume shows fill up to FEWEST_STORIES.
    """
    strong = sorted((item for item in found if item.bullets),
                    key=lambda item: (PART_WEIGHTS[item.part], len(item.bullets)), reverse=True)
    told: dict[str, list[str]] = {}
    for item in strong:
        lines = [text for text, _ in item.bullets]
        line = next((text for text in lines if text not in told), lines[0])
        if line in told or len(told) < MOST_STORIES:
            told.setdefault(line, []).append(item.skill)
    for item in found:
        if item.line and (item.line in told or len(told) < FEWEST_STORIES):
            told.setdefault(item.line, []).append(item.skill)
    return [(", ".join(skills), line) for line, skills in told.items()]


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
    """The jobs at the job's company that have a history, this one too, each with that history."""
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
    return next((at for status, at, _ in current_attempt(history) if status == "applied"), None)


def sent_resume(folder: Path, job: Job, applied: datetime | None, fit: Fit, versions: bool) -> str:
    """The resume you most likely sent, as a name to show.

    That is the newest one tailored for the company by the day you applied, or else the resume in fit, the
    version that fits the job best.
    """
    company = _file_part(job.company)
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


def checklist(job: Job, resume: str, links: list[str], *, estimate: bool = False) -> list[str]:
    """What to get ready: the resume you sent, the job and your own links, and the time and place to confirm."""
    return [
        f"Check whether you sent {resume} (unconfirmed)" if estimate else f"Have the resume you sent at hand: {resume}",
        "Links to have ready: " + ", ".join([job.url, *links]),
        "Confirm the time, the time zone and the place or video link, and who you will meet",
    ]


def skill_label(item: Evidence) -> str:
    """The skill and the part of the post it is in, like "Python (required)". Skills in no part go without."""
    return item.skill if item.part == OTHER else f"{item.skill} ({item.part})"


def gap_line(item: Evidence) -> str:
    """What to prepare for a skill your resume doesn't show: an honest answer, never a claim."""
    if item.part == REQUIRED:
        return f"{skill_label(item)}: expect a question on it. Say what you know of it and how you would learn it."
    return f"{skill_label(item)}: say what you know of it, or how you would learn it."


def markdown(pack: Pack, day: date) -> str:
    job = pack.job
    lines = [f"# Interview prep: {job.title} at {job.company}", "",
             f"Made on {day.isoformat()} from what hirejutsu knows about the job and you.", ""]
    lines += _job_lines(pack)
    if pack.practice:
        lines += ["## Interview practice", ""]
        for session in pack.practice.sessions:
            lines += [f"### {session.heading}", "", *(f"- {question}" for question in session.questions), ""]
        lines += ["### Check your examples", "", *(f"- {text}" for text in pack.practice.reminders()), ""]
    lines += _evidence_lines(pack) + _gap_lines(pack)
    lines += ["## Topics to revise", "", *(f"- {line}" for line in _topic_list(pack)), ""]
    lines += _company_lines(pack)
    lines += ["## Questions to ask them", ""]
    lines += [f"{number}. {question}" for number, question in enumerate(pack.questions, start=1)]
    lines += ["", "## Checklist", ""]
    lines += [f"- [ ] {item}" for item in pack.checklist]
    lines += _post_lines(pack)
    return "\n".join(lines) + "\n"


def _job_lines(pack: Pack) -> list[str]:
    """Where the job is, its link and when you applied, then its history."""
    job = pack.job
    applied = applied_on(pack.history)
    facts = [_place(job), job.url, f"id {job.id}", f"applied on {_day(applied)}" if applied else ""]
    lines = ["## The job", "", " | ".join(fact for fact in facts if fact), ""]
    if pack.history:
        lines += [*(f"- {line}" for line in _history(pack.history)), ""]
    return lines


def _evidence_lines(pack: Pack) -> list[str]:
    """Each skill the job asks for with what shows you have it, then the stories to prepare."""
    lines = ["## What they ask, and your evidence", ""]
    for item in shown(pack.evidence):
        lines.append(f"- {skill_label(item)}")
        lines += [f"  - {text} ({where})" for text, where in item.bullets]
        if item.line:
            lines.append(f"  - From your resume: {item.line}")
    if not shown(pack.evidence):
        lines.append(NOTHING_SHOWN if pack.evidence else NO_SKILLS)
    lines.append("")
    if pack.stories:
        lines += ["### Stories to prepare", "",
                  "Prepare a short story for each: the situation, what you did and the result.", ""]
        lines += [f'{number}. {skill}: "{line}"' for number, (skill, line) in enumerate(pack.stories, start=1)]
        lines.append("")
    return lines


def _gap_lines(pack: Pack) -> list[str]:
    missing = gaps(pack.evidence)
    if not missing:
        return ["## Gaps", "", "None found.", ""]
    return ["## Gaps", "", "They ask for these and your resume doesn't show them. Prepare an honest answer for each.",
            "", *(f"- {gap_line(item)}" for item in missing), ""]


def _topic_list(pack: Pack) -> list[str]:
    """The topics to revise, a line for each group, then the years."""
    return [f"{group}: {', '.join(names)}" for group, names in pack.topics.items()] + [pack.years]


def _company_lines(pack: Pack) -> list[str]:
    """Your other applications at the company, the people you know there, who you emailed and its careers page."""
    lines = ["## The company", "", "### Your other applications there", ""]
    lines += [f"- {line}" for line in pack.applications] or ["None."]
    lines += ["", "### People you know there", ""]
    lines += [f"- {_person(person)}: {asked}" for person, asked in pack.people] or ["Nobody you know there."]
    if pack.people:
        lines += ["", "They can tell you about the team and how interviews go there."]
    lines += ["", "### Recruiters you emailed", ""]
    lines += [f"- {line}" for line in pack.emails] or ["None."]
    lines.append("")
    if pack.careers:
        lines += [f"Careers page: {pack.careers}", ""]
    return lines


def _post_lines(pack: Pack) -> list[str]:
    """The job post as it was saved, as posts are often taken down before the interview."""
    post = pack.job.description.strip()
    return ["", "## The job post", "", post] if post else []


def save_pages(pack: Pack, config: Config, day: date) -> list[Path]:
    """Write the pack to prep-<Company>-YYYY-MM-DD.md and .html in the reports folder. Returns the files."""
    folder = config.reports_dir
    folder.mkdir(parents=True, exist_ok=True)
    paths = pack_paths(folder, pack.job, day)
    for path, render in zip(paths, (markdown, html_page)):
        path.write_text(render(pack, day), encoding="utf-8")
    return paths


def pack_paths(folder: Path, job: Job, day: date) -> list[Path]:
    """The pack's two files: those of the job's pack from earlier that day, or else new ones.

    A pack for another job at the company that day keeps its files, and this one is numbered from 2.
    """
    name = "-".join(part for part in ("prep", _file_part(job.company), day.isoformat()) if part)
    for number in count(1):
        end = f"_{number}" if number > 1 else ""
        paths = [folder / f"{name}{end}.md", folder / f"{name}{end}.html"]
        if not any(path.exists() for path in paths) or _saved_for(paths[0]) == job.id:
            return paths


def _saved_for(path: Path) -> int | None:
    """The id of the job a saved pack is for, or None without one."""
    found = SAVED_ID.search(path.read_text(encoding="utf-8")) if path.exists() else None
    return int(found.group(1)) if found else None


def _file_part(text: str) -> str:
    """Text as tailor writes it in file names, like Acme_Inc for "Acme, Inc."."""
    return re.sub(r"[^\w-]+", "_", text).strip("_")


def html_page(pack: Pack, day: date) -> str:
    """The pack as one HTML file that loads nothing from the internet."""
    page = Template(resources.files("hirejutsu").joinpath("data", "prep.html").read_text(encoding="utf-8"))
    heading = escape(f"Interview prep: {pack.job.title} at {pack.job.company}")
    checks = "".join(f'<li><label><input type="checkbox"> {reason_html(item)}</label></li>' for item in pack.checklist)
    parts = [
        _job_html(pack), _practice_html(pack.practice), _evidence_html(pack), _gaps_html(pack),
        "<h2>Topics to revise</h2>\n" + _list_html(_topic_list(pack)),
        _company_html(pack),
        "<h2>Questions to ask them</h2>\n" + _list_html(pack.questions, "ol"),
        f'<h2>Checklist</h2>\n<ul class="checklist">{checks}</ul>',
        _post_html(pack),
    ]
    return page.substitute(
        title=heading,
        heading=heading,
        intro=f"Made on {day:%A}, {day.day} {day:%B %Y} from what hirejutsu knows about the job and you.",
        parts="\n".join(part for part in parts if part),
    )


def _practice_html(practice: Practice | None) -> str:
    if not practice:
        return ""
    parts = ["<h2>Interview practice</h2>"]
    for session in practice.sessions:
        parts.extend([f"<h3>{escape(session.heading)}</h3>", _list_html(session.questions, "ol")])
    parts.extend(["<h3>Check your examples</h3>", _list_html(practice.reminders())])
    return "\n".join(parts)


def _post_html(pack: Pack) -> str:
    """The job post as it was saved, a paragraph for each of its lines. Nothing for a job saved without one."""
    lines = [line.strip() for line in pack.job.description.splitlines() if line.strip()]
    return "<h2>The job post</h2>\n" + "".join(f"<p>{escape(line)}</p>" for line in lines) if lines else ""


def _job_html(pack: Pack) -> str:
    """Where the job is, a link to it and when you applied, then its history."""
    job = pack.job
    applied = applied_on(pack.history)
    link = f'<a href="{escape(web_link(job.url))}" target="_blank" rel="noopener noreferrer">Job post</a>'
    facts = [escape(_place(job)), link, f"id {job.id}", f"applied on {_day(applied)}" if applied else ""]
    html = '<h2>The job</h2>\n<p class="facts">' + "".join(f"<span>{fact}</span>" for fact in facts if fact) + "</p>"
    events = "".join(f'<li><span class="date">{_day(at)}</span> {reason_html(_event(status, note))}</li>'
                     for status, at, note in pack.history)
    return html + (f'\n<ul class="history">{events}</ul>' if events else "")


def _evidence_html(pack: Pack) -> str:
    """Each skill the job asks for with what shows you have it, then the stories to prepare."""
    skills = "\n".join(f"<li>{_skill_html(item)}<ul>{_shown_html(item)}</ul></li>" for item in shown(pack.evidence))
    nothing = NOTHING_SHOWN if pack.evidence else NO_SKILLS
    html = "<h2>What they ask, and your evidence</h2>\n"
    html += f'<ul class="skills">\n{skills}\n</ul>' if skills else f"<p>{nothing}</p>"
    if pack.stories:
        stories = "".join(f'<li><strong>{escape(skill)}</strong>: "{escape(line)}"</li>'
                          for skill, line in pack.stories)
        html += ('\n<h3>Stories to prepare</h3>\n<p class="hint">Prepare a short story for each: the situation, what '
                 f"you did and the result.</p>\n<ol>{stories}</ol>")
    return html


def _skill_html(item: Evidence) -> str:
    part = "" if item.part == OTHER else f' <span class="part">{item.part}</span>'
    return f"<strong>{escape(item.skill)}</strong>{part}"


def _shown_html(item: Evidence) -> str:
    """Your bullets that show a skill, or else the line of your resume that does."""
    if item.bullets:
        return "".join(f'<li>{escape(text)} <span class="where">{escape(where)}</span></li>'
                       for text, where in item.bullets)
    return f"<li>From your resume: {escape(item.line)}</li>"


def _gaps_html(pack: Pack) -> str:
    missing = gaps(pack.evidence)
    if not missing:
        return "<h2>Gaps</h2>\n<p>None found.</p>"
    return ("<h2>Gaps</h2>\n<p class=\"hint\">They ask for these and your resume doesn't show them. Prepare an honest "
            "answer for each.</p>\n" + _list_html([gap_line(item) for item in missing]))


def _company_html(pack: Pack) -> str:
    """Your other applications at the company, the people you know there, who you emailed and its careers page."""
    people = "".join(f"<li>{_person_html(person)}: {escape(asked)}</li>" for person, asked in pack.people)
    if people:
        hint = "They can tell you about the team and how interviews go there."
        people = f'<ul>{people}</ul>\n<p class="hint">{hint}</p>'
    parts = [
        "<h2>The company</h2>",
        "<h3>Your other applications there</h3>", _list_html(pack.applications) or '<p class="none">None.</p>',
        "<h3>People you know there</h3>", people or '<p class="none">Nobody you know there.</p>',
        "<h3>Recruiters you emailed</h3>", _list_html(pack.emails) or '<p class="none">None.</p>',
    ]
    if pack.careers:
        parts.append(f"<p>Careers page: {reason_html(pack.careers)}</p>")
    return "\n".join(parts)


def _person_html(person: Referrer) -> str:
    """The person's name, linked to their profile when there is one, their position and how you know them."""
    name = escape(person.name)
    if person.link:
        name = f'<a href="{escape(web_link(person.link))}" target="_blank" rel="noopener noreferrer">{name}</a>'
    position = f", {escape(person.position)}" if person.position else ""
    how = f" ({escape(person.how)})" if person.how else ""
    return f"{name}{position}{how}"


def _list_html(lines: list[str], tag: str = "ul") -> str:
    """The lines as a list, or nothing when there are none."""
    if not lines:
        return ""
    return f"<{tag}>" + "".join(f"<li>{escape(line)}</li>" for line in lines) + f"</{tag}>"


def _place(job: Job) -> str:
    return job.location or ("Remote" if job.remote else "")


def _history(history: list) -> list[str]:
    """Each status and note of a job on a line, like "2026-11-12 interview: call on Tuesday"."""
    return [f"{_day(at)} {_event(status, note)}" for status, at, note in history]


def _event(status: str | None, note: str) -> str:
    """A status, a note or both, like "interview: call on Tuesday"."""
    return ": ".join(part for part in (status, note) if part)


def _person(person: Referrer) -> str:
    """Like "Priya Sharma, SDE 2 (LinkedIn connection)"."""
    return f"{who(person)} ({person.how})" if person.how else who(person)


def _named(job: Job) -> str:
    return f"{job.title} (id {job.id})"


def _went(history: list) -> list[str]:
    """How an application went, like ["applied on 2026-10-01", "rejected on 2026-10-20"]."""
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


def _listed(bank: Bank) -> list[str]:
    """The skill lines of your bank as a tailored resume writes them, then its summaries."""
    groups = [f"{group}: {', '.join(skills)}" if group else ", ".join(skills) for group, skills in bank.skills.items()]
    return groups + bank.summaries


def _text(bullet: Bullet) -> str:
    """A bullet's text and tags, to match against a skill. Tags are never shown."""
    return " ".join([bullet.text, *bullet.tags])
