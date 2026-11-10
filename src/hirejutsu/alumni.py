"""Looking for people at a company who went to your school or worked where you did. Off by default."""

import re

from .applicant import Applicant
from .contacts import NAME_WORD, PROFILE, mentions
from .referrals import Referrer, company_key, company_words, same_company

# People kept for each company.
MAX_ALUMNI = 3
# How someone found by the search is shown, for a school or an employer you share.
HOW = {"school": "Went to {} too", "work": "Also worked at {}"}


def backgrounds(applicant: Applicant) -> list[tuple[str, str]]:
    """Your schools and the companies you worked at before, as ("school", name) and ("work", name)."""
    # Like the Workday forms, a job without an end date is one you have now.
    current = [job.company for job in applicant.work if not job.end]
    found = [("school", school.school) for school in applicant.education]
    found += [("work", job.company) for job in applicant.work
              if job.end and not any(same_company(job.company, company) for company in current)]
    return list(dict.fromkeys(found))


def alumni_in(results: list[dict], company: str, shared: list[tuple[str, str]]) -> list[Referrer]:
    """People at the company in LinkedIn results whose title or snippet names your school or a past employer."""
    people = {}
    for result in results:
        profile = PROFILE.search(result.get("url") or "")
        person = alumnus(result, company, shared) if profile else None
        if person:
            people.setdefault(profile.group(1).lower(), person)
    return list(people.values())[:MAX_ALUMNI]


def alumnus(result: dict, company: str, shared: list[tuple[str, str]]) -> Referrer | None:
    """Who a result titled like "Priya Nair - Engineer - Acme | LinkedIn" is about, when they share your background."""
    title = result.get("title") or ""
    parts = re.split(r"\s+[-|]\s+", re.sub(r"\s*\|\s*LinkedIn\s*$", "", title, flags=re.IGNORECASE))
    # Credentials come after a comma, as in "Priya Nair, PMP".
    name = parts[0].split(",")[0].strip()
    words = name.split()
    if not 2 <= len(words) <= 4 or not all(NAME_WORD.fullmatch(word) for word in words):
        return None
    if not names_company(" ".join(parts[1:]), company):
        return None
    text = f"{title} {result.get('content') or ''}".replace("&", " and ")
    for kind, background in shared:
        if mentions(text, background.replace("&", " and ")):
            position = "" if same_company(parts[1], company) else parts[1]
            return Referrer(name, company, position, result["url"], how=HOW[kind].format(background))
    return None


def names_company(text: str, company: str) -> bool:
    """True when some run of words in text is the company's name, compared the way same_company compares."""
    key = company_key(company)
    words = company_words(text)
    runs = ("".join(words[start:end]) for start in range(len(words)) for end in range(start + 1, len(words) + 1))
    return bool(key) and key in runs
