"""The bullet bank: your resume as true lines to pick from, kept in resume.yaml in the data folder."""

import json
import re
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from .applicant import School, text
from .errors import ConfigError
from .resume import DATE_RANGE, TITLE_SEPARATORS, TITLE_WORDS, UNTIL_NOW, read_text

SECTIONS = ("summaries", "skills", "work", "projects", "education")
ROLE_FIELDS = ("title", "company", "location", "start", "end", "bullets")
PROJECT_FIELDS = ("name", "link", "bullets")
# Schools are written as in applicant.yaml.
SCHOOL_FIELDS = tuple(item.name for item in fields(School))
# What separates the items of a list on one line. A comma in brackets, as in "AWS (EKS, RDS)", does not.
LIST_SEPARATOR = re.compile(r"[,;|\N{BULLET}\N{MIDDLE DOT}](?![^(]*\))")
# A mark at the start of a line that makes it a bullet. PDFs often turn Word's bullet into U+F0B7.
BULLET = re.compile(
    r"^[-*\N{BULLET}\N{BLACK CIRCLE}\N{WHITE BULLET}\N{TRIANGULAR BULLET}\N{HYPHEN BULLET}\N{BLACK SQUARE}"
    r"\N{BLACK SMALL SQUARE}\N{EN DASH}\N{EM DASH}\N{CHECK MARK}\U0000f0b7\U0000f0a7]\s*"
)
# Resume headings, and the section of the bank their lines go to. "other" is for those it has no place for.
HEADINGS = {
    "summaries": r"(professional |career )?(summary|profile)|objective|about( me)?",
    "skills": r"(technical |key |core )?skills( and tools)?|(core )?competencies|technologies|tech stack",
    "work": r"(work |professional |relevant )?experience|employment( history)?|(work|career) history|internships?",
    "projects": r"(personal |selected |side |key |academic )?projects",
    "education": r"education|academics|academic background|qualifications",
    "other": r"certifications?|certificates|awards?|achievements|honou?rs( and awards)?|publications|languages"
             r"|interests|hobbies|volunteering|activities|courses|training|references",
}
# A link in a project heading, like github.com/asha/streamer or https://asha.dev.
LINK = re.compile(r"https?://\S+|(?:www\.)?[\w-]+(?:\.[\w-]+)+/\S*")
YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
# Words that name a school rather than a degree, and a grade.
SCHOOL = re.compile(r"\b(?:university|college|institute|school|academy|polytechnic|vidyalaya|iit|nit|iiit|bits)\b",
                    re.IGNORECASE)
GRADE = re.compile(r"\b(?:c?gpa|cpi|grade|percentage|score)\b|\d%", re.IGNORECASE)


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
class Project:
    name: str
    link: str = ""
    bullets: list[Bullet] = field(default_factory=list)


@dataclass
class Bank:
    summaries: list[str] = field(default_factory=list)
    skills: dict[str, list[str]] = field(default_factory=dict)
    work: list[Role] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    education: list[School] = field(default_factory=list)


def load_bank(path: Path) -> Bank:
    """Everything in the bank file. A mistake is reported with the entry it is in."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")
    unknown = [key for key in data if key not in SECTIONS]
    if unknown:
        raise ConfigError(f"Unknown section '{unknown[0]}' in {path}. Use {', '.join(SECTIONS)}.")
    return Bank(
        summaries=_summaries(data.get("summaries"), path),
        skills=_skills(data.get("skills"), path),
        work=[Role(**entry) for entry in _entries(data, "work", ROLE_FIELDS, "title", path)],
        projects=[Project(**entry) for entry in _entries(data, "projects", PROJECT_FIELDS, "name", path)],
        education=[School(**entry) for entry in _entries(data, "education", SCHOOL_FIELDS, "school", path)],
    )


def split_list(line: str) -> list[str]:
    """The items of a line like "Python, Go, AWS (EKS, RDS)"."""
    items = (item.rstrip(" .").strip() for item in LIST_SEPARATOR.split(line))
    return [item for item in items if item]


def _summaries(value, path: Path) -> list[str]:
    """The summary lines. A single one can be written as text."""
    if value is None:
        return []
    if isinstance(value, str):
        return [text(value)]
    if not isinstance(value, list):
        raise ConfigError(f"'summaries' in {path} must be a list of lines")
    return [text(line) for line in value if text(line)]


def _skills(value, path: Path) -> dict[str, list[str]]:
    """Skills by group. A plain list is one group named ""."""
    if value is None:
        return {}
    groups = value if isinstance(value, dict) else {"": value}
    return {text(group): _skill_names(names, path) for group, names in groups.items()}


def _skill_names(value, path: Path) -> list[str]:
    """A list of skills, or one line of them."""
    if isinstance(value, str):
        return split_list(value)
    if value is not None and not isinstance(value, list):
        raise ConfigError(f"'skills' in {path} must be a list, or groups like Languages: [Python, Go]")
    return [text(name) for name in value or [] if text(name)]


def _entries(data: dict, key: str, names: tuple, required: str, path: Path) -> list[dict]:
    """The filled in entries of a list section as text, with their bullets. Empty entries are skipped."""
    items = data.get(key) or []
    if not isinstance(items, list):
        raise ConfigError(f"'{key}' in {path} must be a list")
    entries = []
    for number, item in enumerate(items, start=1):
        where = f"'{key}' entry {number} in {path}"
        if not isinstance(item, dict):
            raise ConfigError(f"{where} must be a mapping")
        unknown = [name for name in item if name not in names]
        if unknown:
            raise ConfigError(f"Unknown setting '{unknown[0]}' in {where}")
        entry = {name: text(value) for name, value in item.items() if name != "bullets"}
        if "bullets" in names:
            entry["bullets"] = _bullets(item.get("bullets"), where)
        if not any(entry.values()):
            continue
        if not entry.get(required):
            raise ConfigError(f"{where} needs a {required}")
        entries.append(entry)
    return entries


def _bullets(items, where: str) -> list[Bullet]:
    """The bullets of an entry, leaving out empty ones."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise ConfigError(f"The bullets in {where} must be a list")
    return [_bullet(item, where) for item in items if text(item)]


def _bullet(item, where: str) -> Bullet:
    """A bullet written as text, or as text with tags."""
    if not isinstance(item, dict):
        return Bullet(text(item))
    unknown = [name for name in item if name not in ("text", "tags")]
    if unknown:
        # YAML reads "Led the team: five people" as a setting named "Led the team".
        raise ConfigError(f"Unknown setting '{unknown[0]}' in a bullet of {where}. "
                          "Put quotes around a bullet that has a colon in it.")
    tags = item.get("tags") or []
    tags = [tags] if isinstance(tags, str) else tags
    if not isinstance(tags, list):
        raise ConfigError(f"The tags of a bullet in {where} must be a list")
    bullet = Bullet(text(item.get("text")), [text(tag) for tag in tags])
    if not bullet.text:
        raise ConfigError(f"A bullet in {where} has no text")
    return bullet


def read_resume(path: Path) -> str:
    """The text of a resume. The list paragraphs of a Word file get the bullet mark their text lacks."""
    resume = read_text(path)
    if path.suffix.lower() != ".docx":
        return resume
    # Imported here, as in resume.py, so that other commands start faster.
    from docx import Document

    listed = {paragraph.text for paragraph in Document(str(path)).paragraphs if paragraph.text and _listed(paragraph)}
    return "\n".join(f"- {line}" if line in listed else line for line in resume.splitlines())


def _listed(paragraph) -> bool:
    """True for a paragraph in a list. Word gives those a List style, Google Docs only a number format."""
    properties = paragraph._p.pPr
    style = paragraph.style.name if paragraph.style else ""
    return style.startswith("List") or (properties is not None and properties.numPr is not None)


def from_resume(resume: str) -> tuple[Bank, list[str]]:
    """A bank with the lines of a resume put where they seem to belong, and the lines that fit nowhere."""
    bank, left = Bank(), []
    for section, lines in _sections(resume):
        if section == "summaries":
            bank.summaries += _summary_lines(lines)
        elif section == "skills":
            bank.skills.update(_skill_groups(lines))
        elif section == "work":
            bank.work += [_role(heading, bullets) for heading, bullets in _entries_of(lines)]
        elif section == "projects":
            bank.projects += [_project(heading, bullets) for heading, bullets in _entries_of(lines)]
        elif section == "education":
            for heading, bullets in _entries_of(lines):
                bank.education.append(_school(heading))
                left += bullets
        elif section == "other":
            left += lines
    return bank, left


def _sections(resume: str) -> list[tuple[str, list[str]]]:
    """The lines of a resume under the heading above them. Lines above the first heading come under ""."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in resume.splitlines():
        # Markdown resumes mark headings with # and bold text with **.
        line = re.sub(r"^#+\s*|\*\*", "", line.strip())
        section = _heading(line)
        if section:
            sections.append((section, []))
        elif line:
            sections[-1][1].append(line)
    return sections


def _heading(line: str) -> str | None:
    """The section of the bank a resume heading stands for, or None when the line is no heading."""
    words = " ".join(re.sub(r"[^a-z]", " ", line.lower().replace("&", " and ")).split())
    return next((section for section, pattern in HEADINGS.items() if re.fullmatch(pattern, words)), None)


def _summary_lines(lines: list[str]) -> list[str]:
    """The lines of a summary joined into one, then each of its bullets."""
    paragraph = " ".join(line for line in lines if not BULLET.match(line))
    return ([paragraph] if paragraph else []) + [BULLET.sub("", line) for line in lines if BULLET.match(line)]


def _skill_groups(lines: list[str]) -> dict[str, list[str]]:
    """Skills by group, from lines like "Languages: Python, Go". Without group names they go under ""."""
    groups: dict[str, list[str]] = {}
    group = ""
    for number, line in enumerate(lines):
        line = BULLET.sub("", line)
        label, colon, rest = line.partition(":")
        if colon and len(label.split()) <= 4:
            group, line = label.strip(), rest
        elif number == 0 or not lines[number - 1].endswith(","):
            group = ""
        groups.setdefault(group, []).extend(split_list(line))
    if "" in groups and len(groups) > 1:
        groups["Other"] = groups.pop("")
    return groups


def _entries_of(lines: list[str]) -> list[tuple[str, list[str]]]:
    """The entries of a section as (heading, bullets). A heading can take two lines and a bullet can wrap."""
    entries: list[list] = [["", []]]
    for line in lines:
        heading, bullets = entries[-1]
        if BULLET.match(line):
            bullets.append(BULLET.sub("", line))
        elif _continues(line, bullets):
            bullets[-1] += " " + line
        elif _starts_entry(line, heading, bullets):
            entries.append([line, []])
        elif bullets or (heading and _sentence(line)):
            # A bullet without a mark, as text taken from a PDF often has.
            bullets.append(line)
        else:
            entries[-1][0] = f"{heading} | {line}" if heading else line
    return [(heading, bullets) for heading, bullets in entries if heading or bullets]


def _continues(line: str, bullets: list[str]) -> bool:
    """True if a line is the rest of the bullet before it, cut where the text wrapped."""
    if not bullets:
        return False
    last = bullets[-1]
    return last.endswith(",") or (line[0].islower() and not last.endswith((".", "!", "?")))


def _sentence(line: str) -> bool:
    """True for a line that reads as a sentence rather than a heading: no dates, and a full stop or many words."""
    return not DATE_RANGE.search(line) and (line.endswith(".") or len(line.split()) > 8)


def _starts_entry(line: str, heading: str, bullets: list[str]) -> bool:
    """True if a line without a bullet mark begins the next job, project or school."""
    if not bullets:
        return bool(DATE_RANGE.search(line) and DATE_RANGE.search(heading))
    short = len(line.split()) <= 4 and not line.endswith(".")
    named = DATE_RANGE.search(line) or LINK.search(line) or any(_is_title(part) for part in _parts(line))
    return short or bool(named)


def _role(heading: str, bullets: list[str]) -> Role:
    """A job from a heading like "Senior Engineer | Acme | Pune | Jan 2021 - Present", and its bullets."""
    start, end, rest = _dates(heading)
    parts = _parts(rest)
    title = next((part for part in parts if _is_title(part)), parts[0] if parts else "")
    others = [part for part in parts if part != title]
    company = others[0] if others else ""
    return Role(title, company, ", ".join(others[1:]), start, end, [Bullet(line) for line in bullets])


def _project(heading: str, bullets: list[str]) -> Project:
    """A project from a heading like "Streamer | github.com/asha/streamer", and its bullets."""
    link = LINK.search(heading)
    parts = _parts(_dates(heading.replace(link.group(), " ") if link else heading)[2])
    link_text = link.group().rstrip(").,") if link else ""
    return Project(parts[0] if parts else link_text, link_text, [Bullet(line) for line in bullets])


def _school(heading: str) -> School:
    """A school from a heading like "B.E. Computer Engineering, University of Mumbai, 2014 - 2018"."""
    start, end, rest = _dates(heading)
    year = None if start or end else YEAR.search(rest)
    if year:
        end, rest = year.group(), rest[:year.start()] + rest[year.end():]
    parts = _parts(rest)
    grade = next((part for part in parts if GRADE.search(part)), "")
    school = next((part for part in parts if SCHOOL.search(part) and part != grade), "")
    others = [part for part in parts if part not in (school, grade)]
    if not school and others:
        school = others.pop(0)
    return School(school, ", ".join(others), "", start, end, grade)


def _dates(heading: str) -> tuple[str, str, str]:
    """The start and end of the dates in a heading, and the heading without them. An end at present is ""."""
    found = DATE_RANGE.search(heading)
    if not found:
        return "", "", heading
    end = "" if re.fullmatch(UNTIL_NOW, found.group(2), re.IGNORECASE) else found.group(2)
    return found.group(1).strip(" ,"), end.strip(" ,"), f"{heading[:found.start()]} | {heading[found.end():]}"


def _parts(heading: str) -> list[str]:
    """The parts of a heading between separators like | , ( and " at "."""
    return [part.strip() for part in TITLE_SEPARATORS.split(heading) if part.strip()]


def _is_title(part: str) -> bool:
    """True for a short, capitalized part with a job title word, like "Senior Engineer"."""
    word = TITLE_WORDS.search(part)
    return bool(word) and word.group()[0].isupper() and part[0].isupper() and len(part.split()) <= 6


def starter_text(bank: Bank, left: list[str]) -> str:
    """The bank as a resume.yaml that explains itself, with the lines that fit nowhere as comments at the end."""
    lines = [
        '# Your resume as a bank of true lines to pick from. For each job, "hirejutsu tailor <id>" puts',
        "# the ones that fit it best on one page. It never changes your words or adds any. Your name and",
        "# contact details come from applicant.yaml.",
        "",
        "# Lines to open the resume with. Each resume gets the one that names most of the job's skills.",
        "summaries:" + ("" if bank.summaries else " []"),
        *(f"  - {_quoted(line)}" for line in bank.summaries),
        "",
        "# Your skills by group. The skills the job names go first in each group.",
        *_skill_lines(bank.skills),
        "",
        "# Your jobs, newest first. Leave end empty for your current job. A bullet can have tags, words",
        "# that count when matching a job but are never printed:",
        '#   - text: "Cut query times by 40%."',
        "#     tags: [PostgreSQL, performance]",
        *_section_lines("work", bank.work, ROLE_FIELDS),
        "",
        "# A project goes on a resume when it shows skills of the job that your jobs don't, like",
        '#   - name: "Streamer"',
        '#     link: "https://github.com/you/streamer"',
        '#     bullets: ["Streams card payments through Kafka."]',
        *_section_lines("projects", bank.projects, PROJECT_FIELDS),
        "",
        "# Your schools, written as in applicant.yaml.",
        *_section_lines("education", bank.education, SCHOOL_FIELDS),
    ]
    if left:
        lines += ["", "# Lines from your resume that fit none of the sections above. Move any you want into them."]
        lines += [f"# {line}" for line in left]
    return "\n".join(lines) + "\n"


def _skill_lines(skills: dict[str, list[str]]) -> list[str]:
    if not skills:
        return ["skills: {}"]
    if list(skills) == [""]:
        return [f"skills: {_quoted(skills[''])}"]
    return ["skills:", *(f"  {_quoted(group)}: {_quoted(names)}" for group, names in skills.items())]


def _section_lines(key: str, entries: list, names: tuple) -> list[str]:
    """A list section with each setting of each entry, empty ones too, so you see what you can fill in."""
    if not entries:
        return [f"{key}: []"]
    lines = [f"{key}:"]
    for entry in entries:
        for number, name in enumerate(names):
            start = "  - " if number == 0 else "    "
            value = getattr(entry, name)
            if name == "bullets":
                lines.append(f"{start}bullets:" + ("" if value else " []"))
                lines += [f"      - {_quoted(bullet.text)}" for bullet in value]
            else:
                lines.append(f"{start}{name}: {_quoted(value)}" if value else f"{start}{name}:")
    return lines


def _quoted(value) -> str:
    """A value written so that YAML reads back exactly the same text, colons and all."""
    return json.dumps(value, ensure_ascii=False)
