"""Reading what a job asks for that you may not have: a spoken language, a short notice period or a work permit."""

import re

LANGUAGES = (
    "English", "German", "French", "Spanish", "Portuguese", "Italian", "Dutch", "Flemish", "Swedish", "Norwegian",
    "Danish", "Finnish", "Icelandic", "Polish", "Czech", "Slovak", "Hungarian", "Romanian", "Bulgarian", "Greek",
    "Turkish", "Russian", "Ukrainian", "Serbian", "Croatian", "Slovenian", "Estonian", "Latvian", "Lithuanian",
    "Hebrew", "Arabic", "Persian", "Farsi", "Hindi", "Urdu", "Bengali", "Bangla", "Punjabi", "Gujarati", "Marathi",
    "Tamil", "Telugu", "Kannada", "Malayalam", "Japanese", "Korean", "Chinese", "Mandarin", "Cantonese",
    "Vietnamese", "Thai", "Indonesian", "Malay", "Tagalog", "Filipino", "Swahili", "Catalan",
)
NAMES = {name.lower(): name for name in LANGUAGES}
# A capitalized language name and what may follow a language, as in "fluent German," or "German (C1)".
# "German company" and "German-speaking customers" don't count.
LANGUAGE = re.compile(
    r"\b(?=[A-Z])(?i:(" + "|".join(NAMES) + r"))\b"
    r"(?=\s*(?:$|[,.;:!?()/&+]|-\s|(?i:and|or|as|is|are|at|to|language|languages|skills?|knowledge|proficiency|"
    r"fluency|fluent|fluently|native|mother|speaker|speakers|written|spoken|level|required|must|mandatory|"
    r"essential|[abc][12]|n[1-3])\b))"
)
# Words that make a language a must, as in "fluent German", "German (C1)" or "Spanish is required".
REQUIRED = re.compile(
    r"\b(?:fluent|fluency|fluently|native|mother tongue|bilingual|proficient|proficiency|business[- ]level|command|"
    r"excellent|very good|spoken|speak|required|requirement|mandatory|must|essential|necessary|[abc][12]\+?|"
    r"n[1-3]|jlpt|hsk)(?!\w)",
    re.IGNORECASE,
)
# Words that make something optional, as in "German is a plus" or "no German needed".
OPTIONAL = re.compile(
    r"\b(?:plus(?:es)?|bonus|nice|prefer\w*|advantage\w*|desirable|desired|ideal\w*|benefici\w*|asset|helpful|"
    r"useful|optional|welcome|appreciated|would|not|no|don't|learn\w*)\b",
    re.IGNORECASE,
)
SENTENCE_END = re.compile(r"[.;!?|\N{BULLET}]")


def missing_language(text: str, spoken: list[str]) -> str:
    """The first language text clearly requires that is not in spoken, or "" when there is none."""
    known = {name.strip().lower() for name in spoken}
    return next((name for name in _required_languages(text) if name.lower() not in known), "")


def _required_languages(text: str) -> list[str]:
    required = []
    for line in text.splitlines():
        for sentence in SENTENCE_END.split(line):
            required += _sentence_languages(sentence)
    return required


def _sentence_languages(sentence: str) -> list[str]:
    """The languages a sentence requires."""
    found, listed = [], False
    for clause in sentence.split(","):
        names = [NAMES[name.lower()] for name in LANGUAGE.findall(clause)]
        asked = REQUIRED.search(clause) or listed and _only_languages(clause)
        required = bool(names and asked) and not OPTIONAL.search(clause)
        if required:
            found += names
        listed = required
    return found


def _only_languages(clause: str) -> bool:
    """True for a clause like "German and French" that just goes on with a list of languages."""
    words = re.findall(r"[A-Za-z]+", clause)
    return bool(words) and all(word.lower() in NAMES or word.lower() in ("and", "or") for word in words)
