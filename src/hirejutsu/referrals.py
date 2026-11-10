"""Who you know at the companies of your picks, and asking them for a referral. Nothing here sends anything."""

import re
import unicodedata

# Words that say what kind of company it is rather than which one, so "Razorpay Software Private
# Limited" is the same company as "Razorpay".
FILLER_WORDS = {
    "pvt", "private", "ltd", "limited", "inc", "incorporated", "llc", "llp", "plc", "corp", "corporation",
    "co", "company", "gmbh", "ag", "pte", "pty", "the", "and", "com", "technologies", "technology", "software",
    "labs", "india", "solutions", "services", "systems",
}
BRACKETS = re.compile(r"\([^)]*\)")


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
