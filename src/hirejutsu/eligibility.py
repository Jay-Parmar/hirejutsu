"""Reading what a job asks for that you may not have: a spoken language, a short notice period or a work permit."""

import re

from .applicant import load_applicant
from .config import Config
from .errors import ConfigError

LANGUAGES = (
    "English", "German", "French", "Spanish", "Portuguese", "Italian", "Dutch", "Flemish", "Swedish", "Norwegian",
    "Danish", "Finnish", "Icelandic", "Polish", "Czech", "Slovak", "Hungarian", "Romanian", "Bulgarian", "Greek",
    "Turkish", "Russian", "Ukrainian", "Serbian", "Croatian", "Slovenian", "Estonian", "Latvian", "Lithuanian",
    "Hebrew", "Arabic", "Persian", "Farsi", "Hindi", "Urdu", "Bengali", "Bangla", "Punjabi", "Gujarati", "Marathi",
    "Tamil", "Telugu", "Kannada", "Malayalam", "Japanese", "Korean", "Chinese", "Mandarin", "Cantonese",
    "Vietnamese", "Thai", "Indonesian", "Malay", "Tagalog", "Filipino", "Swahili", "Catalan",
)
NAMES = {name.lower(): name for name in LANGUAGES}
# Other names for the same language, so a job asking for Mandarin is fine when you speak Chinese.
SAME_LANGUAGE = {
    "mandarin": "chinese", "farsi": "persian", "bangla": "bengali", "tagalog": "filipino", "flemish": "dutch",
}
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
CHOICE = re.compile(r"\bor\b|/", re.IGNORECASE)

# Wording about notice periods and joining, as in "notice period: 30 days", "30 days notice", "immediate joiners"
# or "can join within 15 days". These match lower case text.
NOTICE = re.compile(
    r"notice period|(?<!privacy )notice\s*:|\bnp\s*:|joining\s*(?:time|date)?\s*:|joiners?\b|"
    r"\bjoin(?:ing)?\s+(?:with)?in\b|\bjoin\w*\s+immediately|immediate(?:ly)?\s+join|"
    r"\b(?:days?|weeks?|months?)'?\s+(?:of\s+|or\s+less(?:er)?\s+)?notice"
)
# Words that make a notice period a wish rather than a limit, as in "immediate joiners preferred".
WISH = re.compile(
    r"\b(?:prefer\w*|ideal\w*|priority|plus|advantage\w*|bonus|nice|desir\w*|buy\s?out|negotiable|serving|flexible)\b"
)
DURATION = re.compile(r"\b(immediate(?:ly)?)\b|(?<![\d.])(\d+(?:\.\d+)?|a|an|one|two|three)\s*(day|week|month)s?\b")
CLAUSE_END = re.compile(r"[,;!?|\n]|\.(?!\d)")
UNIT_DAYS = {"day": 1, "week": 7, "month": 30}
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}

# A capitalized place, like US, U.S., United States of America or Canada. The capital tells US from "us".
PLACE = r"(?:(?:[A-Z]\.){2,}|[A-Z][A-Za-z]+)(?:[ \t]+(?:of[ \t]+)?(?:(?:[A-Z]\.){2,}|[A-Z][A-Za-z]+))*"
# One or more places on one line, like "the US or Canada" or "Germany, Austria and Switzerland".
PLACES = rf"(?:the[ \t]+)?{PLACE}(?:[ \t]*(?:,|/|&|\bor\b|\band\b)[ \t]*(?:the[ \t]+)?{PLACE})*"
WORK_LIMITS = [re.compile(pattern) for pattern in (
    # authorized to work in the US, the right to work in the UK
    rf"(?i:\b(?:authori[sz]ed|eligible|permitted|entitled|authori[sz]ation|right)\s+to\s+work\s+"
    rf"(?:for\s+(?:any|an)\s+employer\s+)?(?:in|within)\s+)(?P<places>{PLACES})",
    # must be located in Canada, should be based in the EU, needs to reside in Germany
    rf"(?i:\b(?:must|should|needs?\s+to|ha(?:ve|s)\s+to|required\s+to)\s+(?:currently\s+)?(?:be\s+)?"
    rf"(?:located|based|residing|living|reside|live)\s+(?:in|within)\s+)(?P<places>{PLACES})",
    # only open to candidates based in the EU
    rf"(?i:\b(?:only|open\s+to|limited\s+to|restricted\s+to|available\s+to)\s+(?:candidates|applicants|people|those)\s+"
    rf"(?:who\s+are\s+)?(?:currently\s+)?(?:(?:located|based|residing|living)\s+)?(?:in|within)\s+)(?P<places>{PLACES})",
    # we can only hire in the US
    rf"(?i:\bonly\s+hire\s+(?:in|from|within)\s+)(?P<places>{PLACES})",
    # must be a resident of Canada, open to citizens of the EU
    rf"(?i:\b(?:must\s+be|only|open\s+to|limited\s+to|restricted\s+to)\s+(?:an?\s+)?(?:legal\s+|permanent\s+)?"
    rf"(?:residents?|citizens?)\s+of\s+)(?P<places>{PLACES})",
    # open to US-based candidates only, must be US based
    rf"(?i:\b(?:must\s+be|only|open\s+to|limited\s+to|restricted\s+to|available\s+to)\s+(?:candidates\s+|applicants\s+)?)"
    rf"(?P<places>{PLACE})(?i:[- ]based\b)",
    # must be a U.S. citizen
    rf"(?i:\bmust\s+be\s+an?\s+)(?P<places>{PLACE})\s+(?i:citizen)",
    # open to US citizens, requires US citizens
    rf"(?i:\b(?:only|open\s+to|limited\s+to|restricted\s+to|available\s+to|requires?)\s+)"
    rf"(?P<places>{PLACE})\s+(?i:citizens)",
    # US citizens only, U.S. citizenship required, US work authorization required
    rf"(?P<places>{PLACE})\s+(?i:(?:citizens?|citizenship|residents|work\s+authori[sz]ation|work\s+permit)\s+"
    rf"(?:only|(?:is\s+)?required))",
)]
GREEN_CARD = re.compile(r"\bgreen\s?card\s+holders?\b", re.IGNORECASE)
CLEARANCE = re.compile(r"\b(?:security|secret|ts/sci)\s+clearance\b|\bts/sci\b", re.IGNORECASE)
# Countries other than the US whose security clearances job posts ask for.
CLEARANCE_PLACES = {
    "uk": "the UK", "british": "the UK", "canada": "Canada", "canadian": "Canada", "australia": "Australia",
    "australian": "Australia",
}
CLEARANCE_PLACE = re.compile(r"\b(?:" + "|".join(CLEARANCE_PLACES) + r")\b", re.IGNORECASE)
DEMONYMS = {
    "American": "the US", "British": "the UK", "Canadian": "Canada", "Australian": "Australia", "Indian": "India",
    "European": "the EU",
}
# Places that take "the", as in "only for people who can work in the US".
ARTICLE = re.compile(r"(?:[A-Z]\.){2,}|(?:US|USA|UK|EU|EEA|UAE)\b|United\s|European\s|Netherlands|Philippines")
# "No" in "with no sponsorship" belongs to the next clause.
WORK_CLAUSE = re.compile(r"[,.;:!?()\n]|\b(?:with|without|and|but|because)\b", re.IGNORECASE)
TIME_ZONE = re.compile(
    r"(?i:\b(?:time|times|timezones?|zones?|hours|standard)\b)"
    r"|\b(?:[ECMP][SD]?T|GMT|UTC|CET|CEST|EET|IST|BST|AEST|SGT|JST)\b"
)


def missing_language(text: str, spoken: list[str]) -> str:
    """The first language text clearly requires that is not in spoken, or "" when there is none."""
    known = {_same(name) for name in spoken}
    for choices in _required_languages(text):
        if not any(_same(name) in known for name in choices):
            return " or ".join(choices)
    return ""


def _required_languages(text: str) -> list[list[str]]:
    """The languages text requires, in groups where any one will do, leaving out nice to have parts."""
    required = []
    optional_part = False
    for line in text.splitlines():
        heading = _heading(line)
        if heading is not None:
            optional_part = heading
        if not optional_part and LANGUAGE.search(line):
            for sentence in SENTENCE_END.split(line):
                required += _sentence_languages(sentence)
    return required


def _heading(line: str) -> bool | None:
    """For a heading, whether it starts a nice to have part. None for a line that is not a heading."""
    line = line.strip()
    if line.startswith(("#", "**")) or line.rstrip("*").endswith(":"):
        return bool(OPTIONAL.search(line))
    # A short line like "Nice to have" or "Bonus points" that is not a list item is a heading too.
    if not line.startswith(("-", "*", "\N{BULLET}")) and len(line.split()) <= 5 and OPTIONAL.search(line):
        return None if LANGUAGE.search(line) else True
    return None


def _sentence_languages(sentence: str) -> list[list[str]]:
    """The languages a sentence requires, as one group of choices when it says "German or French"."""
    found, choice, listed = [], False, False
    for clause in sentence.split(","):
        names = [NAMES[name.lower()] for name in LANGUAGE.findall(clause)]
        asked = REQUIRED.search(clause) or listed and _only_languages(clause)
        required = bool(names and asked) and not OPTIONAL.search(clause)
        if required:
            found += names
            choice = choice or _choice(clause)
        listed = required
    return [found] if choice else [[name] for name in found]


def _choice(clause: str) -> bool:
    """True when "or" or "/" stands between two languages, as in "German or French"."""
    spans = [match.span() for match in LANGUAGE.finditer(clause)]
    return any(CHOICE.search(clause[end:start]) for (_, end), (start, _) in zip(spans, spans[1:]))


def _only_languages(clause: str) -> bool:
    """True for a clause like "German and French" that just goes on with a list of languages."""
    words = re.findall(r"[A-Za-z]+", clause)
    return bool(words) and all(word.lower() in NAMES or word.lower() in ("and", "or") for word in words)


def _same(name: str) -> str:
    name = name.strip().lower()
    return SAME_LANGUAGE.get(name, name)


def max_notice_days(text: str) -> int | None:
    """The longest notice period in days a job accepts, or None when it sets no clear limit."""
    text = text.lower()
    if not NOTICE.search(text):
        return None
    limits = []
    for clause in CLAUSE_END.split(text):
        if NOTICE.search(clause) and not WISH.search(clause):
            days = [_days(match) for match in DURATION.finditer(clause)]
            limits += [max(days)] if days else []
    return max(limits) if limits else None


def notice_days(answer: str) -> int | None:
    """Days of notice in an answer like "60 days", "2 months", "Immediate" or "30", or None."""
    answer = answer.strip().lower()
    if answer.isdigit():
        return int(answer)
    match = DURATION.search(answer)
    return _days(match) if match else None


def applicant_notice(config: Config) -> int | None:
    """Your notice period from answers.notice_period in applicant.yaml, or None when it is missing or unclear."""
    try:
        answer = load_applicant(config).answers.get("notice_period", "")
    except ConfigError:
        return None
    return notice_days(answer)


def _days(match: re.Match) -> int:
    if match[1]:
        return 0
    number = NUMBER_WORDS.get(match[2]) or float(match[2])
    return round(number * UNIT_DAYS[match[3]])


def work_places(text: str) -> list[str]:
    """Places a job limits who may apply to, like "the US" for "must be authorized to work in the US"."""
    found = sorted(_work_limits(text), key=lambda pair: pair[0].start())
    return [place for match, place in found if not OPTIONAL.search(_around(text, match))]


def _work_limits(text: str):
    """Each phrase in text that limits who may apply, with the places it names."""
    for pattern in WORK_LIMITS:
        for match in pattern.finditer(text):
            if not _time_zone(text, match):
                yield match, _named(match["places"])
    for match in GREEN_CARD.finditer(text):
        yield match, "the US"
    for match in CLEARANCE.finditer(text):
        named = CLEARANCE_PLACE.search(_around(text, match))
        yield match, CLEARANCE_PLACES[named.group().lower()] if named else "the US"


def _around(text: str, match: re.Match) -> str:
    """The three words before a phrase and the rest of its clause, where "preferred" or "no" would be."""
    head = WORK_CLAUSE.split(text[max(0, match.start() - 60):match.start()])[-1].split()[-3:]
    tail = WORK_CLAUSE.split(text[match.end():match.end() + 80], maxsplit=1)[0]
    return f"{' '.join(head)} {tail}"


def _time_zone(text: str, match: re.Match) -> bool:
    """True when the places are time zones, as in "must be located in EST" or "in Pacific time"."""
    next_word = (text[match.end():match.end() + 20].split() or [""])[0]
    return bool(TIME_ZONE.search(f"{match['places']} {next_word}"))


def _named(places: str) -> str:
    """Places as the explain text names them, like "the US" for US and Canada for Canadian."""
    if places in DEMONYMS:
        return DEMONYMS[places]
    return f"the {places}" if ARTICLE.match(places) else places
