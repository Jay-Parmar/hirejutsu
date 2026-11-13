"""Companies: the career pages hirejutsu reads, as hirejutsu companies lists, adds, checks and stars them."""

import itertools
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from ...alerts import is_starred
from ...app import App
from ...commands.companies import CHECK_WORKERS, board_from, board_state, check_boards, plain_name, source_for
from ...companies import (
    ATSES, Company, drop_companies, find_boards, load_companies, read_starred, read_user, save_companies,
    star_company, unstar_company,
)
from ...direct import careers_page
from ...errors import HirejutsuError
from ...followups import count
from ...report import source_label, web_link
from ..routes import ApiError, NotFound, Request, route
from ..tasks import Task

# The tasks of the Companies screen, which reach the sites of the boards.
ADD, CHECK, DISCOVER = "Add a company", "Check pages", "Find companies"
# A check says how far it got each time this many more boards are done.
EVERY = 25


@route("GET", "/api/companies")
def companies(request: Request) -> dict:
    """The companies hirejutsu reads, built-in and your own, by name, and the names you starred."""
    home = request.app.home
    found = sorted(load_companies(request.app.config), key=lambda company: company.name.lower())
    own = {company.key for company in read_user(home)[0]}
    starred = read_starred(home)
    return {
        "companies": [row(company, company.key in own, starred) for company in found],
        "atses": [[ats, ats_name(ats)] for ats in ATSES],
        "starred": starred,
    }


def row(company: Company, own: bool, starred: list[str]) -> dict:
    """A company as a row of the Companies screen, with the careers page its board lists its jobs on."""
    return {
        "key": company.key,
        "name": company.name,
        "ats": company.ats,
        "board": company.slug,
        "page": web_link(careers_page(company)),
        "own": own,
        "starred": is_starred(company.name, starred),
    }


def ats_name(ats: str) -> str:
    """The name of an ATS, like Greenhouse or Zoho Recruit."""
    return source_label(ats).removesuffix(" career pages")


@route("POST", "/api/companies/star")
def star(request: Request) -> dict:
    """Get an alert for every new matching job at a company, as companies star does. Any company name will do."""
    name = named(request)
    starred = star_company(request.app.home, name)
    return {"message": f"{name} is starred." if starred else f"{name} is starred already.", **stars(request)}


@route("POST", "/api/companies/unstar")
def unstar(request: Request) -> dict:
    """Stop the alerts for every job at a company, as companies unstar does."""
    name = named(request)
    if not unstar_company(request.app.home, name):
        raise ApiError(f"{name} is not starred")
    return {"message": f"{name} is no longer starred.", **stars(request)}


def named(request: Request) -> str:
    """The company name a request names."""
    name = request.text("name").strip()
    if not name:
        raise ApiError("Name the company")
    return name


def stars(request: Request) -> dict:
    """The names you starred, and the keys of the companies in the list they stand for."""
    starred = read_starred(request.app.home)
    found = load_companies(request.app.config)
    return {"starred": starred, "keys": [company.key for company in found if is_starred(company.name, starred)]}


@route("POST", "/api/companies/remove")
def remove(request: Request) -> dict:
    """Stop fetching companies by their keys, built-in ones too, as companies remove and check --prune do."""
    found = named_companies(request)
    path = drop_companies(request.app.home, found)
    if len(found) == 1:
        return {"message": f"Removed {found[0].name} ({found[0].key}). It is listed under removed in {path.name}."}
    return {"message": f"Stopped fetching {len(found)} boards. They are listed under removed in {path.name}."}


def named_companies(request: Request) -> list[Company]:
    """The companies in the list whose keys a request names, each once."""
    keys = request.body.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(key, str) for key in keys):
        raise ApiError("keys must be a list of companies, like lever:acme")
    listed = {company.key: company for company in load_companies(request.app.config)}
    missing = [key for key in keys if key not in listed]
    if missing:
        raise NotFound(f"{missing[0]} is not in the list")
    return [listed[key] for key in dict.fromkeys(keys)]


@route("POST", "/api/companies/add")
def add(request: Request) -> dict:
    """Start adding a company from its careers page or a job link, as companies add does. Its board is asked first."""
    link = request.text("link").strip()
    if not link:
        raise ApiError("Paste the link to its careers page or one of its jobs")
    board = board_from(link)
    name = request.text("name").strip()
    task = request.server.tasks.start(ADD, lambda app, task: add_board(app, task, board, name))
    return {"task": task.view()}


def add_board(app: App, task: Task, board: Company, name: str) -> dict:
    """companies add: the board goes in companies.yaml once it lists jobs, by the name given or else its own."""
    task.say(f"Checking {board.key}")
    state, jobs, note = board_state(source_for(app, board.ats), board)
    if state != "live":
        problem = "could not be checked" if state == "unknown" else "is not a live job board"
        raise HirejutsuError(f"{board.key} {problem}: {note}")
    company = Company(board.ats, board.slug, name or note or plain_name(board))
    save_companies(app.home, [company])
    return {"summary": f"Added {company.name} ({company.key}) with {count(jobs, 'open job')}."}


@route("POST", "/api/companies/check")
def check(request: Request) -> dict:
    """Start checking that the boards of the companies named still list jobs, as companies check does."""
    found = named_companies(request)
    task = request.server.tasks.start(CHECK, lambda app, task: check_pages(app, task, found))
    return {"task": task.view()}


def check_pages(app: App, task: Task, companies: list[Company]) -> dict:
    """companies check, saying how far it got as it goes. The boards that are not live come back with why."""
    task.say(f"Checking {count(len(companies), 'board')}")
    sources = {ats: source_for(app, ats) for ats in {company.ats for company in companies}}
    lock, done = threading.Lock(), itertools.count(1)

    def checked(company: Company) -> tuple[str, int, str]:
        found = board_state(sources[company.ats], company)
        # Boards are checked side by side, so two can be done at once.
        with lock:
            number = next(done)
            if number % EVERY == 0 or number == len(companies):
                task.say(f"Checked {number} of {len(companies)}")
        return found

    with ThreadPoolExecutor(max_workers=CHECK_WORKERS) as pool:
        states = list(pool.map(checked, companies))
    counts = Counter(state for state, _, _ in states)
    boards = [
        {"key": company.key, "name": company.name, "page": web_link(careers_page(company)), "state": state,
         "why": note}
        for company, (state, _, note) in zip(companies, states) if state != "live"
    ]
    summary = (f"Checked {count(len(companies), 'board')}: {counts['live']} live, {counts['dead']} dead, "
               f"{counts['unknown']} could not be checked.")
    return {"summary": summary, "boards": boards}


@route("POST", "/api/companies/discover")
def discover(request: Request) -> dict:
    """Start adding the companies whose boards your saved jobs link to, as companies discover does."""
    return {"task": request.server.tasks.start(DISCOVER, discover_boards).view()}


def discover_boards(app: App, task: Task) -> dict:
    """companies discover: each new board that saved jobs link to goes in companies.yaml once it lists jobs."""
    task.say("Looking for links to career pages in your saved jobs")
    found = new_boards(app)
    if not found:
        return {"summary": "No new company boards in the saved jobs.", "added": [], "skipped": []}
    boards = [board for board, _ in found.values()]
    task.say(f"Checking {count(len(boards), 'new board')}")
    added, skipped = [], []
    for (board, seen_as), (state, jobs, note) in zip(found.values(), check_boards(app, boards)):
        if state == "live":
            added.append((Company(board.ats, board.slug, note or seen_as or plain_name(board)), jobs))
        else:
            skipped.append(f"Skipped {board.key}, not a live board: {note}")
    if not added:
        return {"summary": f"Found {count(len(boards), 'new board')}, but none lists jobs.", "added": [],
                "skipped": skipped}
    save_companies(app.home, [company for company, _ in added])
    lines = [f"Added {company.name} ({company.key}) with {count(jobs, 'open job')}" for company, jobs in added]
    return {"summary": f"Added {count(len(added), 'company', 'companies')}.", "added": lines, "skipped": skipped}


def new_boards(app: App) -> dict[str, tuple[Company, str]]:
    """The boards saved jobs link to that are not in the list and were not removed, each with its job's company."""
    known = {company.key for company in load_companies(app.config)} | set(read_user(app.home)[1])
    found: dict[str, tuple[Company, str]] = {}
    for job in app.store.find_jobs():
        for ats, slug in sorted(find_boards(f"{job.url}\n{job.description}")):
            board = Company(ats, slug)
            if board.key not in known:
                found.setdefault(board.key, (board, job.company))
    return found
