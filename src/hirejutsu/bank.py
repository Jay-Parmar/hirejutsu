"""The bullet bank: your resume as true lines to pick from, kept in resume.yaml in the data folder."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .applicant import text
from .errors import ConfigError

ROLE_FIELDS = ("title", "company", "location", "start", "end", "bullets")


@dataclass
class Bullet:
    text: str
    # Words the bullet shows without naming them. They count when matching a job and are never printed.
    tags: list[str] = field(default_factory=list)


@dataclass
class Role:
    title: str
    company: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Bank:
    summaries: list[str] = field(default_factory=list)
    skills: dict[str, list[str]] = field(default_factory=dict)
    work: list[Role] = field(default_factory=list)


def load_bank(path: Path) -> Bank:
    """The summaries, skills and jobs in the bank file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")
    return Bank(
        summaries=[text(line) for line in data.get("summaries") or []],
        skills={text(group): [text(skill) for skill in skills] for group, skills in (data.get("skills") or {}).items()},
        work=[Role(**entry) for entry in _entries(data, "work", ROLE_FIELDS)],
    )


def _entries(data: dict, key: str, names: tuple) -> list[dict]:
    """The entries of a list section as text, with their bullets."""
    entries = []
    for item in data.get(key) or []:
        entry = {name: text(value) for name, value in item.items() if name in names and name != "bullets"}
        entry["bullets"] = [_bullet(line) for line in item.get("bullets") or []]
        entries.append(entry)
    return entries


def _bullet(item) -> Bullet:
    """A bullet written as text, or as text with tags."""
    if not isinstance(item, dict):
        return Bullet(text(item))
    tags = item.get("tags") or []
    return Bullet(text(item.get("text")), [text(tag) for tag in ([tags] if isinstance(tags, str) else tags)])
