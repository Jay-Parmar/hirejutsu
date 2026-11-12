"""Resumes and cover notes tailored to one job, made only from the lines in your bullet bank.

Everything here picks and orders what you wrote. Nothing is rewritten or added.
"""

import re
from collections import Counter
from dataclasses import dataclass
from functools import cache

from .bank import Bank, Bullet, Project, Role
from .models import Job
from .ranking import STOPWORDS, WORD, has_term
from .resume import UNTIL_NOW, find_skills, skill_terms, spellings, term_pattern

# Most bullets the newest job keeps, then the next ones. Every older job keeps the last number.
KEEP = (6, 4, 3, 2)
PROJECT_KEEP = 2


@dataclass
class Wanted:
    """What a job asks for: the skills it names, each with all its spellings, and the words it uses most."""

    skills: dict[str, list[tuple[str, bool]]]
    words: set[str]


@dataclass
class Pick:
    """A bullet for the resume, how well it fits, and its entry: jobs count from the newest, then projects."""

    entry: int
    bullet: Bullet
    fit: tuple[int, int]


@dataclass
class Resume:
    """What goes on a resume for one job, in order."""

    job: Job
    wanted: Wanted
    summary: str
    skills: dict[str, list[str]]
    roles: list[Role]
    projects: list[Project]
    picks: list[Pick]


def resume_for(job: Job, bank: Bank) -> Resume:
    """A resume for the job from your bank: the bullets and summary that fit it best, and its skills first."""
    want = wanted(job, bank)
    roles = by_date(bank.work)
    picks = role_picks(roles, want)
    picks += project_picks(bank.projects, len(roles), picks, want)
    return Resume(job, want, summary(bank, want), skill_groups(bank, want), roles, bank.projects, picks)


def wanted(job: Job, bank: Bank) -> Wanted:
    """The known skills the job names, then the skills of your bank it names that the known ones lack."""
    text = f"{job.title}\n{job.description}"
    names = find_skills(text)
    seen = {_key(name) for name in names}
    for skill in bank_skills(bank):
        if _key(skill) not in seen and shows(text, spellings(skill)):
            names.append(skill)
            seen.add(_key(skill))
    return Wanted({name: spellings(name) for name in names}, job_words(job))


def bank_skills(bank: Bank) -> list[str]:
    """The skills in your skill groups and the tags of your bullets."""
    tags = [tag for entry in [*bank.work, *bank.projects] for bullet in entry.bullets for tag in bullet.tags]
    return [skill for skills in bank.skills.values() for skill in skills] + tags


def job_words(job: Job) -> set[str]:
    """The words of the job's title, and the words its description uses more than once."""
    counts = Counter(words(job.description))
    return set(words(job.title)) | {word for word, times in counts.items() if times > 1}


def words(text: str) -> list[str]:
    """The words of text worth matching, made singular, without stopwords and the names of known skills."""
    names = _main_names()
    found = []
    for word in WORD.findall(text.lower()):
        if len(word) > 2 and word[0].isalpha() and word not in STOPWORDS and word not in names:
            found.append(word[:-1] if word.endswith("s") and not word.endswith("ss") else word)
    return found


def by_date(roles: list[Role]) -> list[Role]:
    """Jobs newest first: current ones, then by the years they ended and began. Jobs that tie keep their order."""
    return sorted(roles, key=lambda role: (_current(role), _year(role.end), _year(role.start)), reverse=True)


def _current(role: Role) -> bool:
    """True for a job without an end date, or one that ends at present."""
    return not role.end or re.fullmatch(UNTIL_NOW, role.end, re.IGNORECASE) is not None


def _year(value: str) -> int:
    found = re.search(r"(?:19|20)\d\d", value)
    return int(found.group()) if found else 0


def role_picks(roles: list[Role], want: Wanted) -> list[Pick]:
    """The bullets that fit the job best under each job, the newest job keeping the most."""
    picks = []
    for entry, role in enumerate(roles):
        candidates = [Pick(entry, bullet, fit(bullet, want)) for bullet in role.bullets]
        picks += best(candidates, KEEP[min(entry, len(KEEP) - 1)])
    return picks


def project_picks(projects: list[Project], first: int, picks: list[Pick], want: Wanted) -> list[Pick]:
    """Bullets of projects that show skills of the job that the bullets picked before them don't."""
    seen = {skill for pick in picks for skill in shown(_text(pick.bullet), want)}
    added = []
    for entry, project in enumerate(projects, start=first):
        new = [Pick(entry, bullet, fit(bullet, want)) for bullet in project.bullets
               if set(shown(_text(bullet), want)) - seen]
        kept = best(new, PROJECT_KEEP)
        seen.update(skill for pick in kept for skill in shown(_text(pick.bullet), want))
        added += kept
    return added


def best(picks: list[Pick], keep: int) -> list[Pick]:
    """The keep picks that fit best, in the order given. Earlier ones win ties."""
    ranked = sorted(range(len(picks)), key=lambda place: picks[place].fit, reverse=True)
    return [picks[place] for place in sorted(ranked[:keep])]


def fit(bullet: Bullet, want: Wanted) -> tuple[int, int]:
    """How many of the job's skills a bullet shows, then how many of its words. Its tags count too."""
    text = _text(bullet)
    return len(shown(text, want)), len(want.words & set(words(text)))


def _text(bullet: Bullet) -> str:
    """A bullet's text and tags, to match against a job."""
    return " ".join([bullet.text, *bullet.tags])


def summary(bank: Bank, want: Wanted) -> str:
    """The summary line that names the most of the job's skills. The first one wins a tie."""
    return max(bank.summaries, key=lambda line: len(shown(line, want)), default="")


def skill_groups(bank: Bank, want: Wanted) -> dict[str, list[str]]:
    """Each skill group with the job's skills first, both parts in the order you wrote them."""
    asked = {_key(skill) for skill in want.skills}
    return {group: sorted(skills, key=lambda skill: _key(skill) not in asked) for group, skills in bank.skills.items()}


def shown(text: str, want: Wanted) -> list[str]:
    """The job's skills that text names."""
    return [skill for skill, spelled in want.skills.items() if shows(text, spelled)]


def shows(text: str, spelled: list[tuple[str, bool]]) -> bool:
    """True if text names a skill in any of its spellings."""
    lowered = text.lower()
    return any(
        term_pattern(spelling, True).search(text) if exact else has_term(lowered, spelling.lower())
        for spelling, exact in spelled
    )


@cache
def _main_names() -> dict[str, str]:
    """Every spelling of a known skill in lower case, and the skill's main name."""
    return {term.lower(): name for term, name, _ in skill_terms()}


def _key(skill: str) -> str:
    """The same text for every spelling of a skill, like "postgresql" for Postgres."""
    return _main_names().get(skill.lower(), skill).lower()
