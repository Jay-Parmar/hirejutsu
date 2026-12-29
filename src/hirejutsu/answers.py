"""Use confirmed facts only on the same employer board and question."""

import re
from datetime import date
from urllib.parse import urlsplit

from .applicant import Applicant, ConfirmedAnswer
from .companies import GREENHOUSE_HOSTS, LOCALE
from .forms import ANSWERABLE, Field, Report, answer_key, fillable, words

WORK_RIGHTS = {"authorized_to_work", "needs_sponsorship"}
SALARY = {"current_salary", "expected_salary"}
SCOPED = WORK_RIGHTS | SALARY | {"worked_here_before", "start_date"}
PERIOD = re.compile(r"\b(annual(?:ly)?|(?:per |a |/)?(?:year|month|week|day|hour)(?:ly)?|daily)\b", re.I)
CURRENCY = re.compile(r"\b(?:USD|INR|EUR|GBP|CAD|AUD|NZD|SGD|CHF|AED|JPY|CNY|HKD|ZAR|BRL|MXN)\b", re.I)
NEGATED = re.compile(r"\b(?:without|not|never|no|won't|don't|cannot|can't|unable|unwilling)\b", re.I)


def employer_board(link: str) -> str:
    """The employer part of a supported HTTPS posting."""
    try:
        parsed = urlsplit(link)
    except ValueError:
        return ""
    host = parsed.netloc.lower()
    if parsed.scheme != "https" or host != parsed.hostname or re.search(r"[\s\\]", link):
        return ""
    parts = parsed.path.strip("/").split("/")
    if host.endswith(".myworkdayjobs.com"):
        return host
    if host.endswith(".myworkdaysite.com") and LOCALE.fullmatch(parts[0]):
        parts = parts[1:]
    if host.endswith(".myworkdaysite.com") and len(parts) >= 2 and parts[0] == "recruiting":
        return f"{host}/recruiting/{parts[1]}" if re.fullmatch(r"[\w-]+", parts[1]) else ""
    if host in GREENHOUSE_HOSTS:
        if host.startswith("boards."):
            host = "job-" + host
    elif host not in ("jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"):
        return ""
    slug = parts[0]
    if slug == "embed" or not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9_.-]|%20)*", slug):
        return ""
    return f"{host}/{slug}"


def problem(fact: ConfirmedAnswer) -> tuple[str, str] | None:
    """Return the first detail that would make a saved answer unsafe to reuse."""
    if not employer_board(fact.board):
        return "board", "Paste a hosted Lever, Greenhouse, Ashby or Workday URL"
    try:
        if date.fromisoformat(fact.confirmed_on) > date.today():
            return "confirmed_on", "Choose today or an earlier date"
    except ValueError:
        return "confirmed_on", "Use a date like 2026-01-31"
    label = fact.question
    key = answer_key(label)
    if key not in SCOPED or NEGATED.search(label) or not fillable(Field(0, label=label)):
        return "question", "Leave this wording for manual review"
    if key in WORK_RIGHTS:
        if not fact.country or not re.search(r"(?<!\w)" + re.escape(fact.country) + r"(?!\w)", label):
            return "country", "Use the country exactly as named in this question"
    if key in WORK_RIGHTS or key == "worked_here_before":
        if fact.answer.casefold() not in ("yes", "no"):
            return "answer", "Enter Yes or No"
    if key in SALARY:
        if len(CURRENCY.findall(label)) != 1 or len(PERIOD.findall(label)) != 1:
            return "question", "Use a question with one currency code and pay period, like annual USD"
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", fact.answer):
            return "answer", "Enter the amount in the requested currency and period using digits"
    if key == "start_date":
        try:
            if date.fromisoformat(fact.answer) < date.today():
                return "answer", "Update the start date"
        except ValueError:
            return "answer", "Enter the start date as YYYY-MM-DD"
    return None


def answer(details: Applicant, item: Field, url: str) -> str:
    key = answer_key(item.label)
    if not key or NEGATED.search(item.label) or not fillable(item):
        return ""
    if key in SCOPED:
        board = employer_board(url)
        facts = [fact for fact in details.confirmed_answers
                 if fact.question == item.label and board and employer_board(fact.board) == board]
        if len(facts) != 1 or problem(facts[0]):
            return ""
        value = facts[0].answer
        if item.kind not in ("text", "textarea"):
            exact = sum(option.strip().casefold() == value.casefold() for option in item.options)
            if exact != 1 or sum(words(option) == words(value) for option in item.options) != 1:
                return ""
    else:
        value = details.answers.get(key, "")
        if key == "willing_to_relocate":
            if not re.match(r"are you (willing|open) to relocat", item.label, re.I):
                return ""
        if key == "notice_period":
            if re.search(r"\b(?:date|salary|compensation|pay|days?|weeks?|months?)\b", item.label, re.I):
                return ""
            if re.match(r"(are|do|is|can|will|would)\b", item.label, re.I):
                return ""
    if item.kind in ("text", "textarea") and words(value) in ("yes", "no"):
        if not re.match(r"(are|do|does|did|have|has|is|will|would|can|could)\b", item.label, re.I):
            return ""
    if item.max_length is not None and len(value.encode("utf-16-le")) > 2 * item.max_length:
        return ""
    return value


def fill_questions(page, details: Applicant, report: Report) -> None:
    for item in page.fields():
        if item.kind not in ANSWERABLE:
            continue
        url = page.url
        value = answer(details, item, url)
        if not value:
            continue
        # A previous answer can redraw the form or change the meaning of the next field.
        if item in page.fields() and page.fill(item, value):
            report.filled.append((item.label, value))
            source = {"label": item.label[:250]}
            if answer_key(item.label) in SCOPED:
                board = employer_board(url)
                source["confirmed_on"] = next(
                    fact.confirmed_on for fact in details.confirmed_answers
                    if fact.question == item.label and employer_board(fact.board) == board
                )
            report.answer_sources.append(source)
