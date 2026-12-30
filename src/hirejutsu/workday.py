"""Filling Workday application forms from the applicant details.

Everything here works on a small page object, so it runs the same against the browser
(see browser.py) and against the fake page in the tests.
"""

import re
from dataclasses import replace
from pathlib import Path
from urllib.parse import unquote, urlparse, urlsplit

from .answers import fill_questions
from .applicant import Applicant, Position, School
from .companies import LOCALE
from .config import Config
from .errors import ConfigError, HirejutsuError
from .forms import (
    ANSWERABLE, PAUSE, UPLOADS, Field, Report, Want, dump_fields, fill_values, fillable, find, mentioning,
    settle, words,
)

WORKDAY_DEFAULTS = {"browser": "msedge", "profile_folder": "browser", "max_skills": 10}
BROWSERS = ("msedge", "chrome", "chromium")
JOBS_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.wd[0-9]+)?\.myworkdayjobs\.com")
SITE_HOST = re.compile(r"wd[0-9]+\.myworkdaysite\.com")
APPLY_PAGES = {"applymanually", "autofillwithresume", "usemylastapplication", "applywithlinkedin"}
# The steps hirejutsu knows, found in the progress bar label or, on older pages, the step's data-automation-id.
STEPS = {
    "Review": r"review",
    "Autofill with Resume": r"auto[ -]?fill(?: ?with)? ?r[eé]sum[eé]",
    "My Information": r"my ?information|contact ?information|myinfo",
    "My Experience": r"my ?experience|myexp",
    "Application Questions": r"question",
    "Voluntary Disclosures": r"voluntary ?disclosure",
    "Self Identify": r"self.?identif",
}
STEP_NUMBER = re.compile(r"(current )?step \d+ of \d+", re.IGNORECASE)
ACCOUNT_STEP = re.compile(
    r"(?:\b|applyFlow)(?:sign[ -]?in|log[ -]?in|create[ -]?(?:an? )?account|verify (?:your )?email)(?:Page)?\b",
    re.I,
)
# Headings of the repeating sections on My Experience. Some companies say Professional Experience.
WORK = r"experience|employment"
EDUCATION = r"education"
WEBSITES = r"website|portfolio"
RESUME = r"\b(?:r[eé]sum[eé]|cv)\b"
AUTOFILL_UPLOAD = re.compile(r"upload (?:a file|either DOC, DOCX, HTML, PDF, or TXT file types)(?: \(\d+\s*MB max\))?", re.I)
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


def _hosted_job(value: str, *, allow_board: bool = False) -> tuple[str, str]:
    """The safe URL to open and the same job's identity across hosted Workday URL variants."""
    if not isinstance(value, str) or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return "", ""
    try:
        url = urlsplit(value if "://" in value else f"https://{value}")
        parts = [unquote(part, errors="strict").lower() for part in url.path.rstrip("/").split("/")[1:]]
    except ValueError:
        return "", ""
    if url.scheme != "https" or any(not part.strip() or part in (".", "..") or
                                    re.search(r"[/\\%?#\x00-\x1f\x7f]", part) for part in parts):
        return "", ""
    # Match the entire authority so credentials, port overrides and lookalike domains are rejected.
    host = url.netloc.lower()
    board = host
    if parts and LOCALE.fullmatch(parts[0]):
        parts = parts[1:]
    if SITE_HOST.fullmatch(host):
        if len(parts) < 3 or parts[0] != "recruiting" or not re.fullmatch(r"[a-z0-9-]+", parts[1]):
            return "", ""
        board = f"{parts[1]}.{host.split('.')[0]}.myworkdayjobs.com"
        parts = parts[2:]
        if LOCALE.fullmatch(parts[0]):
            parts = parts[1:]
    elif not JOBS_HOST.fullmatch(host):
        return "", ""
    if allow_board and len(parts) == 1:
        return "", f"{board}/{parts[0]}"
    if len(parts) < 3 or parts[1] != "job":
        return "", ""
    site, posting = parts[0], parts[2:]
    if "apply" in posting:
        index = posting.index("apply")
        tail = posting[index + 1:]
        if tail and (len(tail) != 1 or tail[0] not in APPLY_PAGES):
            return "", ""
        posting = posting[:index]
    if len(posting) not in (1, 2):
        return "", ""
    # Workday can change a title or location while retaining the same requisition suffix.
    suffix = posting[-1].rsplit("_", 1)[-1]
    key = suffix if re.fullmatch(r"[a-z]*-?[0-9]+(?:-[a-z0-9]+)*", suffix) else "/".join(posting)
    return f"https://{host}{url.path.rstrip('/')}", f"{board}/{site}/job/{key}"


def hosted_job_link(value: str) -> str:
    """A hosted Workday job or application link without query parameters or fragments, else empty."""
    return _hosted_job(value)[0]


def job_identity(link: str) -> str:
    """The tenant, career site and posting of a supported job link, else empty."""
    return _hosted_job(link)[1]


def career_site(link: str) -> str:
    """The tenant and career site of a Workday board or posting."""
    return _hosted_job(link, allow_board=True)[1].partition("/job/")[0]


def require_job(link: str, expected: str) -> None:
    """Stop if a form step or a field now belongs to a different posting."""
    if not expected or job_identity(link) != expected:
        raise HirejutsuError("The page does not match the selected Workday job. Filling stopped.")


def job_page(link: str) -> str:
    """A job link in lower case without its scheme, query, language part like /en-US and the apply form after it."""
    url = urlparse(link if "://" in link else f"https://{link}")
    path = re.sub(r"^/[a-z]{2}-[a-z]{2}(?=/)|/apply(/.*)?$|/+$", "", url.path.lower())
    return url.netloc.lower() + path


def steps(page, expected_link: str | None = None):
    """Each step of the application by name as it shows, once per visit, until the Review step.

    Raises WindowClosed when the window is closed.
    """
    expected = job_identity(expected_link) if expected_link is not None else None
    seen = ""
    while True:
        text = page.step()
        # Some tenants include account creation in the progress bar. Wait without
        # reading or dumping any form fields, even if sign-in opens on another site.
        if ACCOUNT_STEP.search(text):
            seen = ""
            page.wait(PAUSE)
            continue
        if text and text != seen:
            if expected is not None:
                require_job(page.url, expected)
            seen = text
            name = step_name(text)
            if name == "Review":
                return
            settle(page)
            if expected is not None:
                require_job(page.url, expected)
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


def require_applicant(fields: list[Field], details: Applicant) -> None:
    """Stop on a conflicting account without logging contact details."""
    for item in fields:
        if item.entry or not item.value.strip() or item.kind not in ("text", "other"):
            continue
        ids = set(item.ids)
        if ids & {"email", "emailAddress"} or re.fullmatch(r"e-?mail( address)?", item.label, re.I):
            expected = details.email
        elif ids & {"legalName--firstName", "legalNameSection_firstName"} or re.fullmatch(
                r"(first|given) name(\(s\))?", item.label, re.I):
            expected = details.first_name
        elif ids & {"legalName--lastName", "legalNameSection_lastName"} or re.fullmatch(
                r"(last|family) name(\(s\))?", item.label, re.I):
            expected = details.last_name
        elif ids & {"phoneNumber", "phone-number"} or item.label.casefold() == "phone number":
            phone = re.sub(r"\D", "", details.phone)
            code = re.sub(r"\D", "", details.phone_code)
            if phone and re.sub(r"\D", "", item.value) in (phone, code + phone):
                continue
            expected = details.phone
        else:
            continue
        if item.value.casefold().split() != expected.casefold().split():
            raise HirejutsuError("The Workday account does not match your details. Check the account before filling.")


class CheckedStep:
    """Recheck a changing form before adding a row or writing to a control."""

    def __init__(self, page, details: Applicant):
        self.page = page
        self.details = details
        if hasattr(page, "expected_applicant"):
            page.expected_applicant = details

    @property
    def url(self) -> str:
        return self.page.url

    def fields(self) -> list[Field]:
        fields = self.page.fields()
        require_applicant(fields, self.details)
        return fields

    def fill(self, field: Field, value: str) -> bool:
        return field in self.fields() and self.page.fill(field, value)

    def add(self, section: str) -> bool:
        self.fields()
        return self.page.add(section)


def fill_step(page, step: str, details: Applicant, skills: list[str] = (), resume: Path | None = None) -> Report:
    """Fill the empty fields hirejutsu knows on one step of the application."""
    page = CheckedStep(page, details)
    report = Report(step)
    if step == "Autofill with Resume":
        fill_resume(page, resume, report)
    elif step == "My Information":
        fill_values(page, information(details), report)
        fill_questions(page, details, report)
    elif step == "My Experience":
        fill_experience(page, details, skills, resume, report)
    elif step == "Application Questions":
        fill_questions(page, details, report)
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
    fill_resume(page, resume, report)
    fill_links(page, details.links, report)


def fill_resume(page, resume: Path | None, report: Report) -> None:
    """Upload only to one unambiguous resume control on the step the applicant opened."""
    if not resume or resume.suffix.lower() not in UPLOADS:
        return
    candidates = []
    for item in page.fields():
        if item.kind != "file" or item.entry:
            continue
        title = f"{item.section} {item.label}"
        if re.search(r"cover letter|additional|supporting|certificate|transcript", title, re.I):
            continue
        # The dedicated Autofill step can show the upload without a separate section heading.
        generic = (report.step == "Autofill with Resume" and not item.section
                   and "file-upload-input-ref" in item.ids and AUTOFILL_UPLOAD.fullmatch(item.label))
        if generic or re.search(RESUME, title, re.I):
            candidates.append(item)
    if len(candidates) == 1 and fillable(candidates[0]) and page.fill(candidates[0], str(resume)):
        report.filled.append((candidates[0].label, resume.name))


def fill_skills(page, skills: list[str], report: Report) -> None:
    """Pick each skill in the skills box, when the box is still empty."""
    want = Want("skills", ("skills", "skillsPrompt"), r"(type to add )?skills")
    found = find(page.fields(), want)
    if not found or not fillable(found):
        return
    label = found.label
    added = []
    for skill in skills:
        # Looked up again for each skill, as the box changes with every pick.
        found = find(page.fields(), want)
        if not found:
            break
        if page.fill(found, skill):
            added.append(skill)
    if added:
        report.filled.append((label, ", ".join(added)))


def fill_links(page, links: dict, report: Report) -> None:
    """LinkedIn goes in its own box when there is one. The other links become websites."""
    linkedin = Want(links.get("linkedin", ""), ("linkedInAccount", "linkedinQuestion"), r"linkedin")
    has_box = find(page.fields(), linkedin) is not None
    fill_values(page, [linkedin], report)
    urls = [url for name, url in links.items() if not (has_box and name == "linkedin")]
    fill_entries(page, WEBSITES, [[Want(url, ("url", "website"), r"url|website|link")] for url in urls], report)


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
        Want(country, ("country",), r"country( ?/ ?region)?$"),
        Want(details.first_name, ("legalName--firstName", "legalNameSection_firstName"), r"(first|given) name"),
        Want(details.last_name, ("legalName--lastName", "legalNameSection_lastName"), r"(last|family) name"),
        Want(address.get("line1", ""), ("addressLine1", "addressSection_addressLine1"), r"address line 1"),
        Want(address.get("line2", ""), ("addressLine2", "addressSection_addressLine2"), r"address line 2\b"),
        Want(address.get("city", ""), ("city", "addressSection_city"), r"city"),
        Want(address.get("state", ""), ("countryRegion", "addressSection_countryRegion"), r"state|province|region"),
        Want(address.get("postal_code", ""), ("postalCode", "addressSection_postalCode"), r"postal code|zip|pin ?code"),
        Want(details.email, ("email",), r"email"),
        Want("Mobile" if details.phone else "", ("phoneType", "phone-device-type"), r"phone device type"),
        Want(phone_code, ("countryPhoneCode", "country-phone-code"), r"country phone code"),
        Want(details.phone, ("phoneNumber", "phone-number"), r"phone number"),
    ]


def fill_entries(page, section: str, rows: list[list[Want]], report: Report) -> None:
    """Complete matching entries or add new ones. Leave ambiguous positions alone."""
    used: set[int] = set()
    for row in rows:
        entries = entries_of(page.fields(), section)
        if section == WORK:
            matches = work_matches(entries, row, rows, used)
            if matches is not None and len(matches) != 1:
                continue
            number = matches[0] if matches else None
        else:
            number = holding(entries, row[0], used)
        number = number or empty_entry(entries, used) or added_entry(page, section, entries)
        if not number:
            continue
        used.add(number)
        fill_values(page, [replace(want, section=section, entry=number) for want in row], report)


def entries_of(fields: list[Field], section: str) -> dict[int, list[Field]]:
    """The fields of each entry of a repeating section, by entry number."""
    found: dict[int, list[Field]] = {}
    for item in fields:
        if item.entry and re.search(section, item.section, re.IGNORECASE):
            found.setdefault(item.entry, []).append(item)
    return found


def employer(value: str) -> str:
    """Ignore company suffixes without treating unrelated names as the same employer."""
    return re.sub(r"(?: (?:inc|llc|ltd|limited|corp|corporation|pvt|private))+$", "", words(value))


def work_matches(entries: dict[int, list[Field]], row: list[Want], rows: list[list[Want]],
                 used: set[int]) -> list[int] | None:
    """Return compatible rows, or None when a new row is safe to add."""
    company = employer(row[0].value)
    candidates = {}
    for number, items in entries.items():
        field = find(items, replace(row[0], entry=number))
        if number not in used and field and company and employer(field.value) == company:
            candidates[number] = items
    if not candidates:
        return None
    positions = [position for position in rows if employer(position[0].value) == company]
    repeated = len(positions) > 1 or len(candidates) > 1
    matches = []
    unresolved = False
    for number, items in candidates.items():
        compatible = [position for position in positions if matches_role(items, position, repeated)]
        if len(compatible) != 1:
            unresolved = True
        elif compatible[0] == row:
            matches.append(number)
    return matches if matches or unresolved else None


def matches_role(items: list[Field], row: list[Want], repeated: bool) -> bool:
    """A repeated employer requires dates as well as a matching title."""
    def value(want: Want) -> str:
        field = find(items, replace(want, entry=items[0].entry))
        return field.value.strip() if field else ""

    _, title, _, current, start, end, _ = row
    if not title.value or value(title).casefold().split() != title.value.casefold().split():
        return False
    if value(current) and not current.value:
        return False
    if repeated and not start.value:
        return False
    for date in (start, end):
        shown = re.sub(r"^(\d)/", r"0\1/", value(date))
        if (shown or repeated) and (month_year(shown) or shown) != date.value:
            return False
    return True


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
    current = entries_of(page.fields(), section)
    added = current.keys() - entries.keys()
    if len(added) != 1:
        return None
    number = added.pop()
    return None if any(item.value for item in current[number]) else number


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
