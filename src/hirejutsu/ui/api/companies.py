"""Companies: the career pages hirejutsu reads, as hirejutsu companies lists, adds, checks and stars them."""

from ...alerts import is_starred
from ...companies import (
    ATSES, Company, drop_companies, load_companies, read_starred, read_user, star_company, unstar_company,
)
from ...direct import careers_page
from ...report import source_label, web_link
from ..routes import ApiError, NotFound, Request, route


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
    keys = request.body.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(key, str) for key in keys):
        raise ApiError("keys must be a list of companies, like lever:acme")
    listed = {company.key: company for company in load_companies(request.app.config)}
    missing = [key for key in keys if key not in listed]
    if missing:
        raise NotFound(f"{missing[0]} is not in the list")
    found = [listed[key] for key in dict.fromkeys(keys)]
    path = drop_companies(request.app.home, found)
    if len(found) == 1:
        return {"message": f"Removed {found[0].name} ({found[0].key}). It is listed under removed in {path.name}."}
    return {"message": f"Stopped fetching {len(found)} boards. They are listed under removed in {path.name}."}
