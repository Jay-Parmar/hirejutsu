"""Resumes and cover notes tailored to one job, made only from the lines in your bullet bank.

Everything here picks and orders what you wrote. Nothing is rewritten or added.
"""

from dataclasses import dataclass
from functools import cache

from .bank import Bank
from .models import Job
from .ranking import has_term
from .resume import find_skills, skill_terms, spellings, term_pattern


@dataclass
class Wanted:
    """What a job asks for: the skills it names, each with all its spellings."""

    skills: dict[str, list[tuple[str, bool]]]


def wanted(job: Job, bank: Bank) -> Wanted:
    """The known skills the job names, then the skills of your bank it names that the known ones lack."""
    text = f"{job.title}\n{job.description}"
    names = find_skills(text)
    seen = {_key(name) for name in names}
    for skill in bank_skills(bank):
        if _key(skill) not in seen and shows(text, spellings(skill)):
            names.append(skill)
            seen.add(_key(skill))
    return Wanted({name: spellings(name) for name in names})


def bank_skills(bank: Bank) -> list[str]:
    """The skills in your skill groups."""
    return [skill for skills in bank.skills.values() for skill in skills]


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
