"""Explain refusals without repeating the provider's instructions or URLs."""

import re

# Match a response code, not e.g. a job id or "429 of 500 boards failed".
TOO_MANY = re.compile(r"(?:\b(?:http|status(?: code)?)[: ]+|^|:\s*)429\b(?! of \d)", re.IGNORECASE)
RATE_LIMIT = re.compile(r"\b(?:rate[- ]limit(?:ed|ing)?|too many requests|throttled)\b", re.IGNORECASE)
BLOCKED = re.compile(r"\b(?:blocked|(?:re)?captcha|proxy|proxies)\b", re.IGNORECASE)
STATUS = re.compile(r"\b(?:http|status(?: code)?)[: ]+([45]\d\d)\b", re.IGNORECASE)
# The store can skip conflicting IDs even if the board's search succeeded.
CONFLICTS = re.compile(r"(?:^| )Skipped conflicting posting IDs \([0-9]+\)\.\Z")


def refusal_advice(note: str) -> str:
    """Only return text we wrote. Old fetches can contain raw provider messages."""
    if TOO_MANY.search(note):
        return "Rate limited (HTTP 429). Wait before retrying."
    if "recaptcha" in note.lower():
        return "The site requested recaptcha verification. Try again later."
    if RATE_LIMIT.search(note):
        return "Rate limited. Wait before retrying."
    if BLOCKED.search(note):
        return "The site blocked the request. Try again later or check the company careers page."
    return ""


def board_note(label: str, message: str) -> str:
    """JobSpy messages can contain request credentials, response bodies and bypass instructions."""
    if advice := refusal_advice(message):
        return advice
    if status := STATUS.search(message):
        return f"{label} response status code {status[1]}"
    if "timed out" in message.lower() or "timeout" in message.lower():
        return f"{label}: timed out"
    if "isn't supported" in message.lower() or "unsupported search filter" in message.lower():
        return f"{label} ignored an unsupported search filter."
    if "python-jobspy is not installed" in message:
        return 'Install python-jobspy with pip install -e ".[jobspy]"'
    if "No search keywords" in message:
        return "Set search.keywords or profile.titles in the config."
    if "Add a city to profile.locations" in message:
        return "Add a city to profile.locations."
    return f"{label} could not complete the search."


def fetch_note(note: str, *, board: str = "") -> str:
    """Keep the search counts on a partial result, even when the provider's note is unsafe."""
    conflicts = CONFLICTS.search(note)
    if conflicts and conflicts.start() == 0:
        return note
    advice = board_note(board, note) if board and note else refusal_advice(note)
    if not advice:
        return note
    coverage = re.match(r"\d+ of \d+ searches completed without errors; \d+ attempted\. ", note)
    return (coverage[0] if coverage else "") + advice + (conflicts[0] if conflicts else "")
