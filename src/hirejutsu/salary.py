"""Reading salaries written as free text, like "$170k - $200k" or "60-100k EUR"."""

import re
from decimal import Decimal

SYMBOLS = {"$": "USD", "\N{EURO SIGN}": "EUR", "\N{POUND SIGN}": "GBP", "\N{INDIAN RUPEE SIGN}": "INR"}
CODE = re.compile(r"\b(?:USD|EUR|GBP|CAD|AUD|NZD|CHF|INR|PLN|SEK|NOK|DKK|SGD|JPY)\b", re.I)
NUMBER = r"(?<![\w.,])(\d+(?:[.,]\d+)*)(?:\s*(k\b))?"
DASH = r"(?:-|\N{EN DASH}|\N{EM DASH}|to)"
SIGN = r"[$\N{EURO SIGN}\N{POUND SIGN}\N{INDIAN RUPEE SIGN}]"
PRICE = rf"(?:{CODE.pattern}\s*)?(?:{SIGN}\s*)?{NUMBER}(?:\s*(?:{CODE.pattern}|{SIGN}))?"
AMOUNT = re.compile(rf"{PRICE}(?:\s*{DASH}\s*{PRICE})?", re.I)
NON_PAY = re.compile(r"\s*(?:(?:\+|plus)\s*)?(?:%|(?:hours?|hrs?|days?|weeks?|months?|years?|yrs?|yoe)\b)", re.I)
# Keep the unit adjacent to its amount. Grouped rupees and amounts already at least
# one lakh in rupees must never be multiplied a second time.
LAKH_NUMBER = r"(?:(?:INR|₹)\s*)?(\d{1,5}(?:\.\d{1,5})?)"
LAKH_UNIT = r"(?:lpa|lakhs?\s+per\s+annum)\b"
LAKH_PAY = re.compile(
    rf"(?<![\w.,]){LAKH_NUMBER}\s*(?:(?:{LAKH_UNIT}\s*)?{DASH}\s*{LAKH_NUMBER}\s*)?"
    rf"(?P<plus>\+\s*)?{LAKH_UNIT}", re.I
)
STARTING_PAY = re.compile(
    r"\b(?:from|starts? at|starting(?: at| salary| pay)?|at least|minimum(?: salary)?)\s*:?\s*$", re.I,
)
MAXIMUM_PAY = re.compile(r"\b(?:up to|at most|maximum(?: salary)?)\s*:?\s*$", re.I)
OPEN_ENDED = re.compile(r"\s*(?:\+(?=\s*(?:$|[/(),.]|per\b|a\b|annually\b))|(?:and up|or more)\b)", re.I)
PAY_LABEL = re.compile(r"\b(?:pay|salary|wage|ctc)\s*:?\s*$", re.I)
EXTRA_PAY = re.compile(r"\s*(?:bonus|equity|allowance|stipend|commission)\b", re.I)
PERIOD = re.compile(
    r"(?P<hour>\b(?:hour|hourly|hr)\b|/\s*h\b)"
    r"|(?P<day>\b(?:day|daily)\b)"
    r"|(?P<week>\b(?:week|weekly|wk)\b)"
    r"|(?P<fortnight>\bfortnight(?:ly)?\b)"
    r"|(?P<month>\b(?:month|monthly|mo)\b)"
    r"|(?P<year>\b(?:year|yearly|yr|annual|annually|annum)\b)",
    re.I,
)
PERIODS_PER_YEAR = {"hour": 2080, "day": 260, "week": 52, "fortnight": 26, "month": 12, "year": 1}
PAY_BEFORE = re.compile(
    r"\b(hourly|daily|weekly|fortnightly|monthly|yearly|annual)"
    r"(?:\s+(?:base|pay|salary|wage|rate|range|of|from|starting|at)){0,5}\s*:?\s*$", re.I,
)
PAY_AFTER = re.compile(rf"\s*(?:[+(]\s*)?(?:(?:per|a|an|each)\s+|/\s*)?(?:{PERIOD.pattern})", re.I)
OTHER_UNIT = re.compile(r"\s*(?:per\b|/\s*[a-z])", re.I)


def salary_bounds(low: float | None, high: float | None) -> tuple[float | None, float | None]:
    """Reject malformed ranges before SQLite can turn flags into pay amounts."""
    for value in (low, high):
        if value is not None and (type(value) not in (int, float) or not 0 <= value < 2**63):
            return None, None
    if low and high and low > high:
        return None, None
    return low or None, high or None


def parse_salary(text: str) -> dict:
    """Salary fields for a Job, or an empty dict when the text has no amount."""
    if lakhs := LAKH_PAY.search(text):
        if _currency(text) not in ("", "INR"):
            return {}
        low = int(Decimal(lakhs[1]) * 100_000)
        high = int(Decimal(lakhs[2]) * 100_000) if lakhs[2] else None
        return _offer(lakhs, low, high, "INR", "year", bool(lakhs["plus"]))
    if re.search(r"\d\s*lakhs?\b", text, re.I):
        # A lakh amount without an annual unit is not an hourly rupee amount.
        return {}
    text = text.strip()
    for found in AMOUNT.finditer(text):
        if NON_PAY.match(text, found.end()) or EXTRA_PAY.match(text, found.end()):
            continue
        currency = _currency(found[0])
        if currency is None:
            return {}
        before = text[max(0, found.start() - 80):found.start()]
        after = PAY_AFTER.match(text, found.end())
        label = PAY_BEFORE.search(before)
        if not (currency or after or label or found[2] or found[4] or PAY_LABEL.search(before) or found[0] == text):
            continue
        low = _amount(found[1], found[2] or found[4])
        high = _amount(found[3], found[4]) if found[3] else None
        if after:
            period = after.lastgroup
        elif label:
            period = salary_period(label[1])
        elif OTHER_UNIT.match(text, found.end()):
            period = ""
        else:
            period = "hour" if (high or low) < 1000 else "year"
        plus = bool(after and OPEN_ENDED.match(text, after.end()))
        return _offer(found, low, high, currency, period, plus)
    return {}


def _offer(found: re.Match, low: float, high: float | None, currency: str, period: str, plus: bool = False) -> dict:
    text = found.string
    if plus or OPEN_ENDED.match(text, found.end()):
        high = None
    elif high is None:
        if MAXIMUM_PAY.search(text, 0, found.start()):
            low, high = None, low
        elif not STARTING_PAY.search(text, 0, found.start()):
            high = low
    return {"salary_min": low, "salary_max": high, "salary_currency": currency, "salary_period": period}


def salary_period(text: str) -> str:
    """year, month, fortnight, week, day or hour for words like "annual" or "/hr"."""
    found = PERIOD.search(text)
    return found.lastgroup if found else ""


def periods_per_year(period: str) -> int | None:
    """Annualize only a complete unit. For example, "half-year" isn't a year."""
    unit = (period or "").strip().lower().removeprefix("per ").strip()
    found = PERIOD.fullmatch(unit)
    return PERIODS_PER_YEAR[found.lastgroup] if found else None


def _amount(digits: str, thousands: str | None) -> float:
    groups = re.split(r"[.,]", digits)
    if len(groups) > 1 and len(groups[-1]) != 3:
        value = float("".join(groups[:-1]) + "." + groups[-1])
    else:
        value = float("".join(groups))
    return value * 1000 if thousands else value


def _currency(text: str) -> str | None:
    codes = {code.upper() for code in CODE.findall(text)}
    symbols = {name for symbol, name in SYMBOLS.items() if symbol in text}
    if len(codes) > 1 or len(symbols) > 1:
        return None
    # A dollar sign alone does not distinguish USD from CAD, AUD and similar codes.
    if codes and symbols == {"USD"} and not codes <= {"USD", "CAD", "AUD", "NZD", "SGD"}:
        return None
    if codes and symbols and codes != symbols and symbols != {"USD"}:
        return None
    return next(iter(codes or symbols), "")
