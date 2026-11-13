"""Interview prep packs: what a job asks, what shows you have it and what to get ready, from what is saved."""

from dataclasses import dataclass, field

from . import tailor
from .bank import Bank, Bullet, Role
from .fit import PART_WEIGHTS, Fit
from .models import Job
from .resume import spellings

# Most bullets shown for one skill, the ones that fit the job best.
MAX_BULLETS = 3
# A story to prepare for each skill your bullets show, at most MOST_STORIES, and for skills only your
# resume shows when there are fewer than FEWEST_STORIES.
FEWEST_STORIES, MOST_STORIES = 3, 5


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


def _bullets(bank: Bank) -> list[tuple[Bullet, str]]:
    """Every bullet of your jobs, newest job first, then of your projects, each with where it is from."""
    found = [(bullet, _role(role)) for role in tailor.by_date(bank.work) for bullet in role.bullets]
    return found + [(bullet, project.name) for project in bank.projects for bullet in project.bullets]


def _role(role: Role) -> str:
    return f"{role.title} at {role.company}" if role.company else role.title


def _text(bullet: Bullet) -> str:
    """A bullet's text and tags, to match against a skill. Tags are never shown."""
    return " ".join([bullet.text, *bullet.tags])
