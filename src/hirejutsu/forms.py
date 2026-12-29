"""What every application form filler shares: the fields of a page, finding them, and your answers.

Everything here works on a small page object, so it runs the same against the browser
(see browser.py) and against the fake page in the tests.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# Forms read these resumes. Other files are left for you to upload.
UPLOADS = (".pdf", ".docx")
# What an application question has to say to get one of your answers.
QUESTIONS = {
    "notice_period": r"notice period|how soon can you (start|join)",
    "start_date": r"earliest (start|joining) date|available to (start|join)",
    "worked_here_before": r"have you (previously |ever )?(worked|been employed)",
    "expected_salary": r"expected\b.{0,30}\b(salary|ctc|compensation|pay)|salary expectation|desired (salary|pay)",
    "current_salary": r"current\b.{0,30}\b(salary|ctc|compensation|pay)",
    "authorized_to_work": r"(authori[sz]ed|eligible|permitted|right) to work|work (permit|authori[sz]ation)",
    "needs_sponsorship": r"sponsor",
    "willing_to_relocate": r"relocat",
    "how_did_you_hear": r"how did you (hear|learn|find)|where did you (hear|see|find)",
}
# Fields a question can be answered in. Dates, files and check boxes are left for you.
ANSWERABLE = ("text", "textarea", "select", "prompt", "radio")
# Fields that ask you to agree to something. Those are always left for you.
CONSENT = r"consent|agree|terms|acknowledg|privacy|certify|attest|signature"
# Seconds between looks at the page.
PAUSE = 1.0


class WindowClosed(Exception):
    """The browser window was closed."""


@dataclass
class Field:
    """One field of a form, as the page reads it."""

    ref: int
    # What the page calls the field: on Workday the data-automation-id of its box, without "formField-", and
    # those of its controls, on other forms the ids and names of its controls.
    ids: tuple = ()
    label: str = ""
    # text, textarea, select, prompt, radio, checkbox, checkboxes, date, file or other.
    kind: str = "text"
    # What it holds now. Empty when nothing is filled in.
    value: str = ""
    required: bool = False
    # The heading of the section it is in, and its entry there when the section repeats, from 1.
    section: str = ""
    entry: int = 0
    # The labels of its radio buttons or check boxes.
    options: tuple = ()
    max_length: int | None = None
    input_type: str = ""


@dataclass
class Want:
    """A value and the field it goes in: one with any of these ids, or else one whose label starts with label."""

    value: str
    ids: tuple
    label: str = ""
    section: str = ""
    entry: int = 0
    # The kinds of field it can go in, like ("file",) for a resume. Empty means any.
    kinds: tuple = ()


@dataclass
class Report:
    """What hirejutsu filled on one step or form, and the empty fields it left for you."""

    step: str
    filled: list = field(default_factory=list)
    left: list = field(default_factory=list)
    answer_sources: list[dict] = field(default_factory=list)


def settle(page) -> None:
    """Wait until the fields of a new step stop changing, for at most ten seconds. Pages draw them bit by bit."""
    last = None
    for _ in range(20):
        shown = [(item.ids, item.label) for item in page.fields()]
        if shown and shown == last:
            return
        last = shown
        page.wait(PAUSE / 2)


def dump_fields(page, name: str, step: str, url: str, folder: Path) -> Path:
    """Save what each field of a step is, never what it holds, in a file named after name and the step."""
    fields = [
        {
            "ids": list(item.ids), "label": item.label, "type": item.kind, "required": item.required,
            "section": item.section, "entry": item.entry,
        }
        for item in page.fields()
    ]
    # The query part of a link can carry more than the job, so it is left out.
    data = {"step": step, "url": url.split("?")[0].split("#")[0], "fields": fields}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}-{datetime.now():%Y-%m-%d-%H%M%S}-{'-'.join(words(step).split()) or 'step'}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def find(fields: list[Field], want: Want) -> Field | None:
    """The field a value goes in, found by its ids first and by its label after that."""
    here = [
        item for item in fields
        if item.entry == want.entry and re.search(want.section, item.section, re.IGNORECASE)
        and (not want.kinds or item.kind in want.kinds)
    ]
    by_id = next((item for item in here if set(item.ids) & set(want.ids)), None)
    if by_id or not want.label:
        return by_id
    return next((item for item in here if re.match(want.label, item.label, re.IGNORECASE)), None)


def fillable(item: Field) -> bool:
    """True for an empty field that does not ask you to agree to something."""
    return not item.value and not re.search(CONSENT, item.label, re.IGNORECASE)


def words(text: str) -> str:
    """Text in lower case without punctuation, for comparing an answer with the options."""
    return " ".join(re.sub(r"[^\w\s/]", "", text.lower()).replace("/", " ").split())


def best_option(answer: str, options: list[str]) -> int | None:
    """The index of the option that is the answer, or else the first one that starts with it."""
    wanted = words(answer)
    if not wanted:
        return None
    found = [words(option) for option in options]
    if wanted in found:
        return found.index(wanted)
    return next((index for index, option in enumerate(found) if option.startswith(wanted + " ")), None)


def place_option(place: str, options: list[str]) -> int | None:
    """The index of the first option that starts with the first part of a place, like Pune, and names its last."""
    parts = [words(part) for part in place.split(",") if words(part)]
    if len(parts) < 2:
        return None
    first, last = f"{parts[0]} ", f" {parts[-1]} "
    found = [f"{words(option)} " for option in options]
    return next((index for index, option in enumerate(found) if option.startswith(first) and last in option), None)


def fill_values(page, wants: list[Want], report: Report) -> None:
    """Put each value in its field, when the field is on the page and still empty."""
    for want in wants:
        if not want.value:
            continue
        found = find(page.fields(), want)
        if found and fillable(found) and page.fill(found, want.value):
            report.filled.append((found.label, Path(want.value).name if found.kind == "file" else want.value))


def mentioning(fields: list[Field], pattern: str) -> Field | None:
    """The first field whose label or choices mention pattern. The disability form only names its choices."""
    return next((item for item in fields if re.search(pattern, " ".join([item.label, *item.options]), re.IGNORECASE)), None)


def answer_key(question: str) -> str | None:
    """The answer a question asks for. A question that fits two, like working without sponsorship, is left for you."""
    keys = [key for key, pattern in QUESTIONS.items() if re.search(pattern, question, re.IGNORECASE)]
    return keys[0] if len(keys) == 1 else None
