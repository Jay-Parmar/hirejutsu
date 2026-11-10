"""Who you know at the companies of your picks, and asking them for a referral. Nothing here sends anything."""

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# Words that say what kind of company it is rather than which one, so "Razorpay Software Private
# Limited" is the same company as "Razorpay".
FILLER_WORDS = {
    "pvt", "private", "ltd", "limited", "inc", "incorporated", "llc", "llp", "plc", "corp", "corporation",
    "co", "company", "gmbh", "ag", "pte", "pty", "the", "and", "com", "technologies", "technology", "software",
    "labs", "india", "solutions", "services", "systems",
}
BRACKETS = re.compile(r"\([^)]*\)")
CONNECTION = "LinkedIn connection"


@dataclass
class Referrer:
    """Someone at a company who could refer you there."""

    name: str
    company: str
    position: str = ""
    link: str = ""
    email: str = ""
    # How you know them, like "worked together at Acme".
    how: str = ""


def read_connections(path: Path) -> list[Referrer]:
    """Your connections from LinkedIn's Connections.csv export, leaving out those without a company."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    # The export starts with a few lines of notes before the header.
    start = next((number for number, line in enumerate(lines) if line.startswith("First Name,")), len(lines))
    people = []
    for row in csv.DictReader(lines[start:]):
        cells = {key: (value or "").strip() for key, value in row.items() if key}
        name = f"{cells.get('First Name', '')} {cells.get('Last Name', '')}".strip()
        if name and cells.get("Company"):
            people.append(Referrer(name, cells["Company"], cells.get("Position", ""), cells.get("URL", ""),
                                   cells.get("Email Address", ""), CONNECTION))
    return people


def company_words(name: str) -> list[str]:
    """The words that tell a company apart, in lower case, without accents, punctuation, brackets or filler."""
    plain = unicodedata.normalize("NFKD", BRACKETS.sub(" ", name)).encode("ascii", "ignore").decode()
    return [word for word in re.findall(r"[a-z0-9]+", plain.lower()) if word not in FILLER_WORDS]


def company_key(name: str) -> str:
    """The company name to compare, like "microsoft" for "Microsoft India (R&D) Pvt. Ltd."."""
    return "".join(company_words(name))


def same_company(one: str, other: str) -> bool:
    """True when two names are the same company. Whole names are compared, so Meta is not Metamorphic."""
    key = company_key(one)
    return bool(key) and key == company_key(other)
