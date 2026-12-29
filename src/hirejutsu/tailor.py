"""Resumes and cover notes tailored to one job, made only from the lines in your bullet bank.

Everything here picks and orders what you wrote. Nothing is rewritten or added.
"""

import hashlib
import json
import re
import textwrap
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import cache
from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import outreach
from .applicant import Applicant, School
from .bank import Bank, Bullet, Project, Role
from .config import Config
from .errors import ConfigError
from .models import Job
from .ranking import STOPWORDS, WORD, has_term
from .resume import MONTHS, UNTIL_NOW, find_skills, skill_terms, spellings, term_pattern

# About 52 lines fit an A4 page in 10.5 to 11pt, with the headings.
TAILOR_DEFAULTS = {"bank": "resume.yaml", "max_lines": 52}
# Most bullets the newest job keeps, then the next ones. Every older job keeps the last number.
KEEP = (6, 4, 3, 2)
PROJECT_KEEP = 2
# Characters on a line of 10.5pt Calibri across an A4 page, a little under what fits, as Word wraps whole words.
LINE = 100
BULLET_LINE = 95
# The name and the headings are bigger and have space around them, about two lines each.
TALL = ("name", "heading")
# How each kind of paragraph starts in the Markdown copy.
MARKS = {"name": "# ", "heading": "## ", "entry": "### ", "bullet": "- "}
# About the most words in a cover note.
NOTE_WORDS = 150
# Where the files go, in the data folder.
FOLDER = "tailored"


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
    applicant: Applicant
    summary: str
    skills: dict[str, list[str]]
    roles: list[Role]
    projects: list[Project]
    picks: list[Pick]
    education: list[School]


@dataclass
class Block:
    """A paragraph of the resume. head is its bold start, if it has one."""

    kind: str
    text: str
    head: str = ""


def load_settings(config: Config) -> dict:
    settings = config.section("tailor", TAILOR_DEFAULTS)
    if not isinstance(settings["max_lines"], int) or settings["max_lines"] < 1:
        raise ConfigError("tailor.max_lines must be a whole number of lines, like 52")
    return settings


def bank_path(config: Config) -> Path:
    """Where your bullet bank is."""
    return config.path(load_settings(config)["bank"])


def resume_for(job: Job, bank: Bank, applicant: Applicant, max_lines: int) -> Resume:
    """A resume for the job from your bank: the bullets and summary that fit it best, and its skills first."""
    want = wanted(job, bank)
    roles = by_date(bank.work)
    picks = role_picks(roles, want)
    picks += project_picks(bank.projects, len(roles), picks, want)
    resume = Resume(job, want, applicant, summary(bank, want), skill_groups(bank, want), roles, bank.projects, picks,
                    bank.education)
    fit_page(resume, max_lines)
    return resume


def fit_page(resume: Resume, max_lines: int) -> None:
    """Drop the bullets that fit the job least until the resume takes at most max_lines lines."""
    while lines(blocks(resume)) > max_lines:
        counts = Counter(pick.entry for pick in resume.picks)
        roles = len(resume.roles)
        places = [place for place, pick in enumerate(resume.picks) if _can_drop(pick.entry, counts, roles)]
        if not places:
            return
        # Of the bullets that fit as little, the one lowest on the page goes first.
        del resume.picks[min(places, key=lambda place: (resume.picks[place].fit, -place))]


def _can_drop(entry: int, counts: Counter, roles: int) -> bool:
    """True if a bullet under this entry may go: never a job's last, and the current job keeps the most."""
    if entry >= roles:
        return True
    older = max((counts[other] for other in range(1, roles)), default=0)
    return counts[entry] > 1 and (entry > 0 or counts[entry] - 1 > older)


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


def matched(resume: Resume) -> list[str]:
    """The job's skills that the resume shows in its summary, skills or bullets. Tags count too."""
    text = "\n".join([resume.summary, *(", ".join(skills) for skills in resume.skills.values()),
                      *(_text(pick.bullet) for pick in resume.picks)])
    return shown(text, resume.wanted)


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


def blocks(resume: Resume) -> list[Block]:
    """The resume as paragraphs: name, contact, summary, skills, experience, projects and education."""
    found = [Block("name", resume.applicant.name)] if resume.applicant.name else []
    details = contact(resume.applicant)
    if details:
        found.append(Block("contact", details))
    if resume.summary:
        found += [Block("heading", "Summary"), Block("text", resume.summary)]
    if resume.skills:
        found.append(Block("heading", "Skills"))
        found += [_skills_block(group, skills) for group, skills in resume.skills.items()]
    if resume.roles:
        found.append(Block("heading", "Experience"))
        for entry, role in enumerate(resume.roles):
            found += [_role_block(role), *_bullet_blocks(resume, entry)]
    projects = [(entry, project) for entry, project in enumerate(resume.projects, start=len(resume.roles))
                if any(pick.entry == entry for pick in resume.picks)]
    if projects:
        found.append(Block("heading", "Projects"))
        for entry, project in projects:
            found += [Block("entry", " | ".join(_filled(project.name, project.link)), project.name),
                      *_bullet_blocks(resume, entry)]
    if resume.education:
        found.append(Block("heading", "Education"))
        found += [_school_block(school) for school in resume.education]
    return found


def contact(applicant: Applicant) -> str:
    """Your city, email, phone and links on one line."""
    place = ", ".join(_filled(applicant.address.get("city", ""), applicant.address.get("country", "")))
    phone = " ".join(_filled(applicant.phone_code, applicant.phone)) if applicant.phone else ""
    return " | ".join(_filled(place, applicant.email, phone, *applicant.links.values()))


def _skills_block(group: str, skills: list[str]) -> Block:
    """A line of skills, after the group name when the group has one."""
    if not group:
        return Block("text", ", ".join(skills))
    return Block("text", f"{group}: {', '.join(skills)}", f"{group}:")


def _role_block(role: Role) -> Block:
    """The title, company, place and dates of a job. A job without an end date is one you have now."""
    dates = _span(role.start, role.end or ("Present" if role.start else ""))
    return Block("entry", " | ".join(_filled(role.title, role.company, role.location, dates)), role.title)


def _bullet_blocks(resume: Resume, entry: int) -> list[Block]:
    """The bullets picked for one job or project."""
    return [Block("bullet", pick.bullet.text) for pick in resume.picks if pick.entry == entry]


def _school_block(school: School) -> Block:
    """The degree, school, years and grade of one school on a line."""
    degree = ", ".join(_filled(school.degree, school.field_of_study))
    parts = _filled(degree, school.school, _span(school.start, school.end), school.grade)
    return Block("text", " | ".join(parts), parts[0])


def _span(start: str, end: str) -> str:
    """Dates as "start - end", or the one that is given."""
    return " - ".join(_filled(_month_year(start), _month_year(end)))


def _month_year(value: str) -> str:
    """A date like 2021-04 as Apr 2021. Other dates stay as written."""
    found = re.fullmatch(r"((?:19|20)\d\d)-(0?[1-9]|1[0-2])", value)
    return f"{MONTHS[int(found.group(2)) - 1].title()} {found.group(1)}" if found else value


def _filled(*parts: str) -> list[str]:
    """The parts that are not empty."""
    return [part for part in parts if part]


def lines(blocks: list[Block]) -> int:
    """About how many lines the blocks take on the page."""
    return sum(2 if block.kind in TALL else _wrapped(block) for block in blocks)


def _wrapped(block: Block) -> int:
    width = BULLET_LINE if block.kind == "bullet" else LINE
    return len(textwrap.wrap(block.text, width)) or 1


def markdown(blocks: list[Block]) -> str:
    """The resume as Markdown, with the same text."""
    lines = []
    for number, block in enumerate(blocks):
        # The bullets of a job stay together. Everything else gets a blank line before it.
        if number and (blocks[number - 1].kind, block.kind) != ("bullet", "bullet"):
            lines.append("")
        text = block.text
        if block.head and block.kind == "text":
            text = f"**{block.head}**{text[len(block.head):]}"
        lines.append(MARKS.get(block.kind, "") + text)
    return "\n".join(lines) + "\n"


def write_docx(blocks: list[Block], path: Path, author: str) -> None:
    """Save the resume as a Word file of one plain column, without tables, text boxes or images."""
    from docx.shared import Pt

    document = new_document(author)
    for block in blocks:
        if block.kind == "heading":
            document.add_paragraph(block.text, style="Heading 1")
        elif block.kind == "bullet":
            document.add_paragraph(block.text, style="List Bullet")
        else:
            paragraph = document.add_paragraph()
            if block.head:
                paragraph.add_run(block.head).bold = True
            rest = paragraph.add_run(block.text[len(block.head):])
            if block.kind == "name":
                rest.bold = True
                rest.font.size = Pt(16)
            elif block.kind == "entry":
                paragraph.paragraph_format.space_before = Pt(3)
                paragraph.paragraph_format.keep_with_next = True
    document.save(str(path))


def new_document(author: str):
    """An empty A4 Word document in 10.5pt Calibri, with small black headings."""
    # Imported here, as in resume.py, so that commands which write no Word file start faster.
    from docx import Document
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    # The file python-docx starts from says python-docx made it in 2013.
    properties = document.core_properties
    properties.author, properties.comments = author, ""
    properties.created = properties.modified = datetime.now(timezone.utc)
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Cm(1.8)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1
    heading = document.styles["Heading 1"]
    heading.font.name = "Calibri"
    heading.font.size = Pt(12)
    heading.font.color.rgb = RGBColor(0, 0, 0)
    heading.paragraph_format.space_before = Pt(8)
    heading.paragraph_format.space_after = Pt(2)
    return document


def cover_note(resume: Resume, years: float | None) -> str:
    """A short note for the application: the role, your years and your two or three best bullets, word for word."""
    # Of the bullets that fit as well, the one higher on the resume comes first.
    picks = sorted(resume.picks, key=lambda pick: pick.fit, reverse=True)
    note = _note(resume, picks[:3], years)
    return note if len(note.split()) <= NOTE_WORDS else _note(resume, picks[:2], years)


def _note(resume: Resume, picks: list[Pick], years: float | None) -> str:
    """The cover note with these bullets."""
    job = resume.job
    opening = [f"I would like to apply for the {outreach.role(job)} at {job.company}."]
    experience = outreach.years_text(years)
    if experience:
        opening.append(f"I have {experience} of experience.")
    if picks:
        opening.append("Here is some of the work I have done:")
    lines = ["Dear Hiring Manager,", "", " ".join(opening)]
    if picks:
        lines += ["", *(f"- {pick.bullet.text}" for pick in picks)]
    lines += ["", "I would be glad to talk more about the role. Thank you for your time.", "", "Best regards,",
              resume.applicant.name]
    return "\n".join(lines).rstrip() + "\n"


def write_note_docx(note: str, path: Path, author: str) -> None:
    """Save the cover note as a Word file, with its bullets as a list."""
    document = new_document(author)
    for line in note.rstrip("\n").split("\n"):
        if line.startswith("- "):
            document.add_paragraph(line[2:], style="List Bullet")
        else:
            document.add_paragraph(line)
    document.save(str(path))


def save(resume: Resume, note: str, config: Config, day: date) -> list[Path]:
    """Write the resume as .docx and .md and the cover note as .txt and .docx. Returns the files."""
    folder = config.home / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    paths = reserve_paths(folder, resume.applicant, resume.job.company, day)
    layout = blocks(resume)
    write_docx(layout, paths[0], resume.applicant.name)
    paths[1].write_text(markdown(layout), encoding="utf-8")
    paths[2].write_text(note, encoding="utf-8")
    write_note_docx(note, paths[3], resume.applicant.name)
    bind_files(config, resume.job, resume.applicant, paths[0], paths[3])
    return paths


def reserve_paths(folder: Path, applicant: Applicant, company: str, day: date) -> list[Path]:
    """The four files to write, numbered from 2 when files of those names exist, so none is overwritten."""
    resume, note = (file_name(applicant, kind, company, day) for kind in ("Resume", "Cover_Note"))
    for number in count(1):
        end = f"_{number}" if number > 1 else ""
        paths = [folder / f"{resume}{end}.docx", folder / f"{resume}{end}.md",
                 folder / f"{note}{end}.txt", folder / f"{note}{end}.docx"]
        if any(path.exists() for path in paths):
            continue
        try:
            paths[0].touch(exist_ok=False)
        except FileExistsError:
            # A concurrent tailor for another job at the company may have claimed this suffix.
            continue
        return paths


def binding_path(config: Config, job_id: int) -> Path:
    return config.home / "tailored-index" / f"{job_id}.json"


def document_revision(job: Job, applicant: Applicant) -> str:
    """Match the posting and the contact details printed on a resume."""
    fields = [job.company, job.title, job.location, job.description, applicant.name, contact(applicant)]
    return hashlib.sha256(json.dumps(fields).encode("utf-8")).hexdigest()


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind_files(config: Config, job: Job, applicant: Applicant, resume: Path, note: Path) -> None:
    """Publish the complete pair together, after both documents have been written."""
    if job.id is None:
        return
    path = binding_path(config, job.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"key": job.key, "url": job.url, "revision": document_revision(job, applicant),
            "resume": resume.name, "resume_hash": file_digest(resume),
            "note": note.name, "note_hash": file_digest(note)}
    temporary = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
    pending = Path(temporary.name)
    try:
        with temporary:
            json.dump(data, temporary, ensure_ascii=False)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def file_name(applicant: Applicant, kind: str, company: str, day: date) -> str:
    """A name like Asha_Rao_Resume_Acme_2026-11-12, with an underscore for spaces and punctuation."""
    parts = [applicant.first_name, applicant.last_name, kind, company, day.isoformat()]
    return "_".join(filter(None, (re.sub(r"[^\w-]+", "_", part).strip("_") for part in parts)))
