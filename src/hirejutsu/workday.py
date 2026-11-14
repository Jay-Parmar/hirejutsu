"""Filling Workday application forms from the applicant details.

Everything here works on a small page object, so it runs the same against the browser
(see browser.py) and against the fake page in the tests.
"""

import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlparse

from .applicant import Applicant, Position, School
from .config import Config
from .errors import ConfigError
from .forms import (
    ANSWERABLE, PAUSE, UPLOADS, Field, Report, Want, answer_key, dump_fields, fill_values, fillable, find, mentioning,
    settle, words,
)

WORKDAY_DEFAULTS = {"browser": "msedge", "profile_folder": "browser", "max_skills": 10}
BROWSERS = ("msedge", "chrome", "chromium")
# The steps hirejutsu knows, found in the progress bar label or, on older pages, the step's data-automation-id.
STEPS = {
    "My Information": r"my ?information|contact ?information|myinfo",
    "My Experience": r"my ?experience|myexp",
    "Application Questions": r"question",
    "Voluntary Disclosures": r"voluntary ?disclosure",
    "Self Identify": r"self.?identif",
    "Review": r"review",
}
STEP_NUMBER = re.compile(r"(current )?step \d+ of \d+", re.IGNORECASE)
# Headings of the repeating sections on My Experience. Some companies say Professional Experience.
WORK = r"experience|employment"
EDUCATION = r"education"
WEBSITES = r"website|portfolio"
RESUME = r"resume|cv"
# Voluntary disclosures: the ids of each question, and what its label or its choices mention.
DISCLOSURES = {
    "gender": (("gender",), r"gender"),
    "ethnicity": (("ethnicity", "ethnicityDropdown", "race"), r"ethnic|race"),
    "veteran_status": (("veteranStatus", "veteran"), r"veteran"),
    "disability": (("disability", "disabilityStatus"), r"disabilit"),
}


def load_settings(config: Config) -> dict:
    """The workday section of the config, with the browser's profile folder as a full path."""
    settings = config.section("workday", WORKDAY_DEFAULTS)
    if settings["browser"] not in BROWSERS:
        raise ConfigError("workday.browser must be msedge, chrome or chromium")
    folder = config.path(settings["profile_folder"]).resolve()
    # A folder of its own keeps the browser away from the Edge or Chrome profile you use every day.
    if config.home.resolve() not in folder.parents:
        raise ConfigError("workday.profile_folder must be a folder inside the data folder")
    settings["profile_folder"] = folder
    return settings


def job_page(link: str) -> str:
    """A job link in lower case without its scheme, query, language part like /en-US and the apply form after it."""
    url = urlparse(link if "://" in link else f"https://{link}")
    path = re.sub(r"^/[a-z]{2}-[a-z]{2}(?=/)|/apply(/.*)?$|/+$", "", url.path.lower())
    return url.netloc.lower() + path


def steps(page):
    """Each step of the application by name as it shows, once per visit, until the Review step.

    Raises WindowClosed when the window is closed.
    """
    seen = ""
    while True:
        text = page.step()
        if text and text != seen:
            seen = text
            name = step_name(text)
            if name == "Review":
                return
            settle(page)
            yield name
        page.wait(PAUSE)


def save_fields(page, step: str, url: str, folder: Path) -> Path:
    """Save what each field of a step is, never what it holds, to send when hirejutsu misses a field."""
    return dump_fields(page, "workday", step, url, folder)


def step_name(text: str) -> str:
    """The name of the step a progress bar label shows. Steps hirejutsu does not know keep their label."""
    for name, pattern in STEPS.items():
        if re.search(pattern, text, re.IGNORECASE):
            return name
    return STEP_NUMBER.sub("", text).strip()


def fill_step(page, step: str, details: Applicant, skills: list[str] = (), resume: Path | None = None) -> Report:
    """Fill the empty fields hirejutsu knows on one step of the application."""
    report = Report(step)
    if step == "My Information":
        fill_values(page, information(details), report)
    elif step == "My Experience":
        fill_experience(page, details, skills, resume, report)
    elif step == "Application Questions":
        fill_questions(page, details.answers, report)
    elif step in ("Voluntary Disclosures", "Self Identify"):
        fill_disclosures(page, details.answers, report)
    # A check box left empty is an answer too, unless the form needs it ticked.
    report.left = [item for item in page.fields() if not item.value and (item.required or item.kind != "checkbox")]
    return report


def fill_experience(page, details: Applicant, skills: list[str], resume: Path | None, report: Report) -> None:
    """Jobs, schools, skills, the resume and links on the My Experience step."""
    fill_entries(page, WORK, [job(position) for position in details.work], report)
    fill_entries(page, EDUCATION, [education(school) for school in details.education], report)
    fill_skills(page, skills, report)
    upload = str(resume) if resume and resume.suffix.lower() in UPLOADS else ""
    fill_values(page, [Want(upload, ("file-upload-input-ref",), r"upload|resume|cv", RESUME)], report)
    fill_links(page, details.links, report)


def fill_skills(page, skills: list[str], report: Report) -> None:
    """Pick each skill in the skills box, when the box is still empty."""
    want = Want("skills", ("skills", "skillsPrompt"), r"(type to add )?skills")
    found = find(page.fields(), want)
    if not found or not fillable(found):
        return
    added = []
    for skill in skills:
        # Looked up again for each skill, as the box changes with every pick.
        found = find(page.fields(), want)
        if found and page.fill(found, skill):
            added.append(skill)
    if added:
        report.filled.append((found.label, ", ".join(added)))


def fill_links(page, links: dict, report: Report) -> None:
    """LinkedIn goes in its own box when there is one. The other links become websites."""
    linkedin = Want(links.get("linkedin", ""), ("linkedInAccount", "linkedinQuestion"), r"linkedin")
    has_box = find(page.fields(), linkedin) is not None
    fill_values(page, [linkedin], report)
    urls = [url for name, url in links.items() if not (has_box and name == "linkedin")]
    fill_entries(page, WEBSITES, [[Want(url, ("url", "website"), r"url|website|link")] for url in urls], report)


def fill_questions(page, answers: dict, report: Report) -> None:
    """Answer each question whose text asks for one of your answers."""
    for question in page.fields():
        key = answer_key(question.label)
        if key and question.kind in ANSWERABLE:
            # Only the box's own id, as the ids inside it, like multiSelectContainer, repeat in other boxes.
            want = Want(answers.get(key, ""), question.ids[:1], re.escape(question.label) + "$")
            fill_values(page, [want], report)


def fill_disclosures(page, answers: dict, report: Report) -> None:
    """Answer the voluntary disclosures you gave answers for. The others are left for you."""
    for key, (ids, pattern) in DISCLOSURES.items():
        answer = answers.get(key, "")
        if not answer:
            continue
        fields = page.fields()
        found = find(fields, Want(answer, ids)) or mentioning(fields, pattern)
        if found and fillable(found) and found.kind in (*ANSWERABLE, "checkboxes") and page.fill(found, answer):
            report.filled.append((found.label, answer))


def information(details: Applicant) -> list[Want]:
    """Where the details go on the My Information step."""
    address, answers = details.address, details.answers
    country = address.get("country", "")
    phone_code = f"{country} ({details.phone_code})" if country and details.phone_code else ""
    return [
        Want(answers.get("how_did_you_hear", ""), ("source", "sourcePrompt"), r"how did you hear"),
        # Most people apply to companies they never worked for, so this one is answered unless told otherwise.
        Want(
            answers.get("worked_here_before", "No"),
            ("candidateIsPreviousWorker", "previousWorker"),
            r"have you (previously|ever) (worked|been employed)",
        ),
        Want(country, ("country",), r"country( ?/ ?region)?$"),
        Want(details.first_name, ("legalName--firstName", "legalNameSection_firstName"), r"(first|given) name"),
        Want(details.last_name, ("legalName--lastName", "legalNameSection_lastName"), r"(last|family) name"),
        Want(address.get("line1", ""), ("addressLine1", "addressSection_addressLine1"), r"address line 1"),
        Want(address.get("city", ""), ("city", "addressSection_city"), r"city"),
        Want(address.get("state", ""), ("countryRegion", "addressSection_countryRegion"), r"state|province|region"),
        Want(address.get("postal_code", ""), ("postalCode", "addressSection_postalCode"), r"postal code|zip|pin ?code"),
        Want(details.email, ("email",), r"email"),
        Want("Mobile" if details.phone else "", ("phoneType", "phone-device-type"), r"phone device type"),
        Want(phone_code, ("countryPhoneCode", "country-phone-code"), r"country phone code"),
        Want(details.phone, ("phoneNumber", "phone-number"), r"phone number"),
    ]


def fill_entries(page, section: str, rows: list[list[Want]], report: Report) -> None:
    """Fill an entry of a repeating section for each row of values, adding entries as needed.

    The first value of a row tells entries apart. An entry that already holds it, like one Workday
    filled in from the resume, is completed instead of getting a second entry.
    """
    used: set[int] = set()
    for row in rows:
        entries = entries_of(page.fields(), section)
        number = holding(entries, row[0], used) or empty_entry(entries, used) or added_entry(page, section, entries)
        if not number:
            return
        used.add(number)
        fill_values(page, [replace(want, section=section, entry=number) for want in row], report)


def entries_of(fields: list[Field], section: str) -> dict[int, list[Field]]:
    """The fields of each entry of a repeating section, by entry number."""
    found: dict[int, list[Field]] = {}
    for item in fields:
        if item.entry and re.search(section, item.section, re.IGNORECASE):
            found.setdefault(item.entry, []).append(item)
    return found


def holding(entries: dict[int, list[Field]], want: Want, used: set[int]) -> int | None:
    """The entry that already holds what want says, like the same company."""
    for number, items in entries.items():
        found = find(items, replace(want, entry=number))
        if number not in used and found and same(found.value, want.value):
            return number
    return None


def empty_entry(entries: dict[int, list[Field]], used: set[int]) -> int | None:
    """The first entry with nothing filled in."""
    for number, items in sorted(entries.items()):
        if number not in used and not any(item.value for item in items):
            return number
    return None


def added_entry(page, section: str, entries: dict[int, list[Field]]) -> int | None:
    """The number of a new entry after clicking the section's Add button."""
    if not page.add(section):
        return None
    number = max(entries_of(page.fields(), section), default=None)
    return None if number in entries else number


def same(first: str, second: str) -> bool:
    """True when one text has every word of the other, as Acme and Acme Inc do."""
    one, other = set(words(first).split()), set(words(second).split())
    return bool(one and other) and (one <= other or other <= one)


def job(position: Position) -> list[Want]:
    """Where one job goes in a Work Experience entry. The company comes first, as it tells jobs apart."""
    return [
        Want(position.company, ("companyName", "company"), r"company"),
        Want(position.title, ("jobTitle",), r"job title"),
        Want(position.location, ("location",), r"location"),
        Want("" if position.end else "Yes", ("currentlyWorkHere",), r"i currently work here"),
        Want(month_year(position.start), ("startDate",), r"from$"),
        Want(month_year(position.end), ("endDate",), r"to$"),
        Want(position.description, ("roleDescription", "description"), r"role description"),
    ]


def education(school: School) -> list[Want]:
    """Where one school goes in an Education entry. The school comes first, as it tells schools apart."""
    return [
        Want(school.school, ("schoolName", "schoolItem", "school"), r"school"),
        Want(school.degree, ("degree",), r"degree"),
        Want(school.field_of_study, ("fieldOfStudy", "field-of-study"), r"field of study"),
        Want(school.grade, ("gradeAverage", "gpa"), r"overall result|grade|gpa"),
        Want(month_year(school.start), ("firstYearAttended", "startDate"), r"from$|first year"),
        Want(month_year(school.end), ("lastYearAttended", "endDate"), r"to$|last year"),
    ]


def month_year(value: str) -> str:
    """A YYYY-MM or YYYY date as Workday writes it, MM/YYYY or YYYY. Other dates are left out."""
    found = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?", value.strip())
    if not found:
        return ""
    year, month = found.groups()
    return f"{int(month):02d}/{year}" if month else year
