"""Companies whose career pages are fetched, and spotting their job board in a URL."""

import re
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from .config import Config
from .errors import HirejutsuError
from .models import _squash

FILE_NAME = "companies.yaml"
COMPANIES_DEFAULTS = {"builtin": True}
USER_HEADER = (
    "# Your own companies for the career page sources, in the same shape as the built-in list.\n"
    "# Boards under removed are never fetched. Companies under starred get an alert for every new\n"
    "# matching job. The hirejutsu companies command rewrites this file.\n"
)
ATSES = (
    "greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "workable",
    "workday", "personio", "breezy", "bamboohr", "teamtailor",
    "darwinbox", "keka", "zohorecruit", "oracle",
)
GREENHOUSE_HOSTS = {
    "boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io",
}
# Boards that live on their own subdomain, by the domain after it.
SUBDOMAINS = {
    "recruitee.com": "recruitee",
    "jobs.personio.de": "personio",
    "jobs.personio.com": "personio",
    "breezy.hr": "breezy",
    "bamboohr.com": "bamboohr",
    "teamtailor.com": "teamtailor",
    "workable.com": "workable",
    "keka.com": "keka",
}
RESERVED = {"www", "app", "api", "apply", "jobs"}
LOCALE = re.compile(r"[a-z]{2}-[a-z]{2}", re.I)
URL_IN_TEXT = re.compile(r"https?://[^\s\"'<>()\[\]]+", re.I)


@dataclass(frozen=True)
class Company:
    ats: str
    slug: str
    name: str = ""

    @property
    def key(self) -> str:
        """ats:slug in lower case, since board names are not case sensitive."""
        return f"{self.ats}:{self.slug}".lower()


def load_companies(config: Config) -> list[Company]:
    """The built-in companies, unless turned off, and the user's own, minus the removed boards."""
    added, removed = read_user(config.home)
    found = {}
    if config.section("companies", COMPANIES_DEFAULTS)["builtin"]:
        found = {company.key: company for company in builtin()}
    found.update((company.key, company) for company in added)
    skipped = set(removed)
    return [company for key, company in found.items() if key not in skipped]


def companies_for(config: Config, ats: str) -> list[Company]:
    return [company for company in load_companies(config) if company.ats == ats]


@cache
def builtin() -> tuple[Company, ...]:
    text = resources.files("hirejutsu").joinpath("data", FILE_NAME).read_text(encoding="utf-8")
    return tuple(parse(yaml.safe_load(text), "the built-in company list"))


def read_user(home: Path) -> tuple[list[Company], list[str]]:
    """The companies in the user's own file and the keys of the boards it removes."""
    data = _user_file(home)
    return parse(data, str(home / FILE_NAME)), [str(key).lower() for key in data.get("removed") or []]


def read_starred(home: Path) -> list[str]:
    """The names of the companies the user starred."""
    return [str(name) for name in _user_file(home).get("starred") or []]


def _user_file(home: Path) -> dict:
    """What the user's own file holds, empty when there is none."""
    path = home / FILE_NAME
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise HirejutsuError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise HirejutsuError(f"{path} must contain a mapping at the top level")
    return data


def write_user(home: Path, companies: list[Company], removed: list[str], starred: list[str] | None = None) -> Path:
    """Rewrite the user's file. The starred companies stay as they are unless starred is given."""
    if starred is None:
        starred = read_starred(home)
    data: dict = {}
    for company in sorted(companies, key=lambda company: (ATSES.index(company.ats), company.key)):
        if company.ats == "workday":
            data.setdefault("workday", []).append({"name": company.name, "url": workday_url(company.slug)})
        else:
            data.setdefault(company.ats, {})[company.slug] = company.name
    if removed:
        data["removed"] = sorted(set(removed))
    if starred:
        data["starred"] = sorted(starred, key=str.lower)
    home.mkdir(parents=True, exist_ok=True)
    path = home / FILE_NAME
    path.write_text(USER_HEADER + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def save_companies(home: Path, companies: list[Company]) -> Path:
    """Add or rename companies in the user's file and take them off its removed list."""
    added, removed = read_user(home)
    keys = {company.key for company in companies}
    kept = [company for company in added if company.key not in keys]
    return write_user(home, kept + companies, [key for key in removed if key not in keys])


def drop_companies(home: Path, companies: list[Company]) -> Path:
    """Take companies out of the user's file and list them as removed, so built-in ones stay out too."""
    added, removed = read_user(home)
    keys = {company.key for company in companies}
    return write_user(home, [company for company in added if company.key not in keys], removed + list(keys))


def star_company(home: Path, name: str) -> bool:
    """Star a company by its name. False when it was starred already."""
    if not _squash(name):
        raise HirejutsuError(f"'{name}' is not a company name")
    starred = read_starred(home)
    if any(same_company(name, other) for other in starred):
        return False
    added, removed = read_user(home)
    write_user(home, added, removed, [*starred, name])
    return True


def unstar_company(home: Path, name: str) -> bool:
    """Take the star off a company. False when it had none."""
    starred = read_starred(home)
    kept = [other for other in starred if not same_company(name, other)]
    if len(kept) == len(starred):
        return False
    added, removed = read_user(home)
    write_user(home, added, removed, kept)
    return True


def same_company(a: str, b: str) -> bool:
    """True for names that differ only in case, punctuation and legal suffixes like Inc."""
    squashed = _squash(a)
    return bool(squashed) and squashed == _squash(b)


def parse(data: dict, where: str) -> list[Company]:
    """Companies from {ats: {board: name}}, where Workday is a list of names and careers page URLs."""
    unknown = sorted(set(data) - set(ATSES) - {"removed", "starred"})
    if unknown:
        raise HirejutsuError(f"Unknown ATS in {where}: {', '.join(unknown)}. Use one of: {', '.join(ATSES)}")
    companies = []
    for ats in ATSES:
        if ats == "workday":
            entries = [(_workday_board(entry.get("url"), where), entry.get("name")) for entry in data.get(ats) or []]
        else:
            entries = (data.get(ats) or {}).items()
        companies += [Company(ats, str(slug), str(name or slug)) for slug, name in entries]
    return companies


def _workday_board(url, where: str) -> str:
    found = detect(str(url or ""))
    if not found or found[0] != "workday":
        raise HirejutsuError(f"Not a Workday careers page in {where}: {url}")
    return found[1]


def workday_url(slug: str) -> str:
    """The careers page of a Workday board written as tenant.wdN/site."""
    host, _, site = slug.partition("/")
    return f"https://{host}.myworkdayjobs.com/{site}"


def detect(text: str) -> tuple[str, str] | None:
    """(ats, board) for a careers page or job URL, or for text like greenhouse:stripe."""
    text = text.strip()
    ats, colon, board = text.partition(":")
    if colon and ats.lower() in ATSES and not board.startswith("//"):
        return (ats.lower(), board.strip()) if board.strip() else None
    url = urlparse(text if "://" in text else f"https://{text}")
    host = (url.hostname or "").lower()
    path = [unquote(part) for part in url.path.split("/") if part]
    first = path[0] if path else ""
    sub, _, domain = host.partition(".")
    if host in GREENHOUSE_HOSTS:
        # Embedded boards name the board in the query, as in /embed/job_board?for=stripe.
        board = parse_qs(url.query).get("for", [""])[0] if first == "embed" else first
        found = "greenhouse", board
    elif host == "boards-api.greenhouse.io":
        found = "greenhouse", segment_after(path, "boards")
    elif host in ("jobs.lever.co", "jobs.eu.lever.co"):
        found = "lever", segment_after(path, "postings") if first == "v0" else first
    elif host in ("api.lever.co", "api.eu.lever.co"):
        found = "lever", segment_after(path, "postings")
    elif host == "jobs.ashbyhq.com":
        found = "ashby", first
    elif host == "api.ashbyhq.com":
        found = "ashby", segment_after(path, "job-board")
    elif host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        found = "smartrecruiters", first
    elif host == "api.smartrecruiters.com":
        found = "smartrecruiters", segment_after(path, "companies")
    elif host == "apply.workable.com":
        board = segment_after(path, "accounts") if first == "api" else first
        # Short links like /j/{code} do not name the account.
        found = "workable", "" if board == "j" else board
    elif domain.endswith(".myworkdayjobs.com") or domain == "myworkdaysite.com":
        found = "workday", _workday(host, [part for part in path if not LOCALE.fullmatch(part)])
    elif domain in ("darwinbox.in", "darwinbox.com") and sub not in RESERVED:
        # Boards on darwinbox.in go by their subdomain, the ones on darwinbox.com by their host.
        board = sub if domain == "darwinbox.in" else host
        # A board shared by a group of companies names the company, as in /ms/candidatev2/a651fd/careers.
        company = segment_after(path, "candidatev2") or segment_after(path, "candidate")
        found = "darwinbox", board if company in ("", "main", "careers") else f"{board}/{company}"
    elif domain.startswith("zohorecruit.") and sub not in RESERVED:
        # Each region has a domain of its own, like acme.zohorecruit.in, so the board is the whole host.
        found = "zohorecruit", host
    elif [part.lower() for part in path[:2]] == ["hcmui", "candidateexperience"]:
        # Oracle career sites share no domain, and some are on the company's own, so the board is host/site.
        site = segment_after(path, "sites")
        found = "oracle", f"{host}/{site}" if site else ""
    elif domain in SUBDOMAINS and sub not in RESERVED:
        found = SUBDOMAINS[domain], sub
    else:
        return None
    return found if found[1] else None


def segment_after(path: list[str], name: str) -> str:
    """The path segment that follows name, as in /v1/boards/{board}."""
    return path[path.index(name) + 1] if name in path[:-1] else ""


def _workday(host: str, path: list[str]) -> str:
    """tenant.wdN/site, the board of a myworkdayjobs.com or myworkdaysite.com URL."""
    labels = host.split(".")
    if labels[1:] == ["myworkdaysite", "com"]:
        return f"{path[1]}.{labels[0]}/{path[2]}" if len(path) > 2 and path[0] == "recruiting" else ""
    if len(labels) != 4 or not path:
        return ""
    if path[0] == "wday":
        return f"{path[2]}.{labels[1]}/{path[3]}" if len(path) > 3 else ""
    return f"{labels[0]}.{labels[1]}/{path[0]}"


def find_boards(text: str) -> set[tuple[str, str]]:
    """Every (ats, board) linked from a piece of text."""
    found = (detect(url.rstrip(".,;:!?")) for url in URL_IN_TEXT.findall(text or ""))
    return {board for board in found if board}
