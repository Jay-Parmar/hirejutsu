"""Companies: the career pages hirejutsu reads, as hirejutsu companies lists, adds, checks and stars them."""

from ...companies import ATSES, Company, load_companies, read_starred, read_user, same_company
from ...direct import careers_page
from ...report import source_label, web_link
from ..routes import Request, route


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
        "starred": any(same_company(company.name, name) for name in starred),
    }


def ats_name(ats: str) -> str:
    """The name of an ATS, like Greenhouse or Zoho Recruit."""
    return source_label(ats).removesuffix(" career pages")
