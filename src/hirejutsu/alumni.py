"""Looking for people at a company who went to your school or worked where you did. Off by default."""

import logging
import re

import requests

from .applicant import Applicant
from .contacts import NAME_WORD, PROFILE, mentions, tavily_search
from .notify import describe
from .referrals import Referrer, company_key, company_words, same_company

log = logging.getLogger(__name__)

# People kept for each company.
MAX_ALUMNI = 3
# How someone found by the search is shown, for a school or an employer you share.
HOW = {"school": "Went to {} too", "work": "Also worked at {}"}
# And how the message to them opens.
OPENERS = {"school": "Like you, I went to {}.", "work": "Like you, I worked at {}."}


def backgrounds(applicant: Applicant) -> list[tuple[str, str]]:
    """Your schools and the companies you worked at before, as ("school", name) and ("work", name)."""
    # Like the Workday forms, a job without an end date is one you have now.
    current = [job.company for job in applicant.work if not job.end]
    found = [("school", school.school) for school in applicant.education]
    found += [("work", job.company) for job in applicant.work
              if job.end and not any(same_company(job.company, company) for company in current)]
    return list(dict.fromkeys(found))


def search(client, search_key: str, companies: list[str], shared: list[tuple[str, str]],
           max_searches: int) -> dict[str, list[Referrer]]:
    """People who share your background at each company, by company_key. Searches at most max_searches companies."""
    found: dict[str, list[Referrer]] = {}
    for company in companies:
        key = company_key(company)
        # A past employer is no common ground with the people who still work there.
        common = [(kind, name) for kind, name in shared if kind == "school" or not same_company(name, company)]
        if not key or key in found or not common:
            continue
        if len(found) >= max_searches:
            break
        query = f"{company} " + " OR ".join(f'"{name}"' for _, name in common)
        try:
            results = tavily_search(client, search_key, query, include_domains=["linkedin.com"], max_results=10)
        except requests.RequestException as exc:
            # A wrong key or a used up plan fails the same way for every company.
            log.warning("The alumni search failed, going on without it: %s", describe(exc))
            break
        found[key] = alumni_in(results, company, common)
    return found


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
            return Referrer(name, company, position, result["url"], how=HOW[kind].format(background),
                            opener=OPENERS[kind].format(background))
    return None


def names_company(text: str, company: str) -> bool:
    """True when some run of words in text is the company's name, compared the way same_company compares."""
    key = company_key(company)
    words = company_words(text)
    runs = ("".join(words[start:end]) for start in range(len(words)) for end in range(start + 1, len(words) + 1))
    return bool(key) and key in runs
