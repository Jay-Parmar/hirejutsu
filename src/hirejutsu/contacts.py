"""Finding who to write to about a job."""

import html
import logging
import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlparse

import requests

from .applicant import EMAIL
from .companies import URL_IN_TEXT
from .http import registered_domain
from .models import Job
from .notify import describe
from .text import clean, html_to_text

log = logging.getLogger(__name__)

TAVILY_URL = "https://api.tavily.com/search"
DUCKDUCKGO_URL = "https://html.duckduckgo.com/html/"
MAX_PUBLIC_PAGES = 12
MAX_LINKED_PAGES = 4
# Recruiters looked up at each company. Each one gives four guessed addresses.
MAX_PEOPLE = 2

# How sure a contact is: written in the job post, a hiring address on the company's site, or a guess.
STATED, SITE, GUESS = "stated", "site", "guess"
# Addresses in job posts that are there for something other than hiring, like the privacy notice.
NOT_FOR_HIRING = ("noreply", "donotreply", "privacy", "security", "legal", "abuse", "support", "accommodation")
SPELLED_AT = re.compile(r"\s*[\[(]\s*at\s*[\])]\s*", re.IGNORECASE)
SPELLED_DOT = re.compile(r"\s*[\[(]\s*dot\s*[\])]\s*", re.IGNORECASE)
# Applicant tracking systems and job boards list the jobs of many companies, so their sites are
# never the company's own.
SHARED_SITES = {
    "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "recruitee.com", "workable.com",
    "myworkdayjobs.com", "myworkdaysite.com", "personio.de", "personio.com", "breezy.hr", "bamboohr.com",
    "teamtailor.com", "remoteok.com", "remotive.com", "weworkremotely.com", "himalayas.app", "jobicy.com",
    "workingnomads.com", "4dayweek.io", "arbeitnow.com", "ycombinator.com", "linkedin.com", "indeed.com",
    "naukri.com", "glassdoor.com", "ziprecruiter.com", "darwinbox.in", "darwinbox.com", "keka.com",
    "zohorecruit.in", "zohorecruit.com", "oraclecloud.com",
}
LEGAL_WORDS = {"inc", "llc", "ltd", "limited", "corp", "gmbh", "pvt", "private"}
# Pages of the company's site that are read for hiring addresses: the home page, careers, jobs and contact.
SITE_PAGES = ("", "careers", "jobs", "contact")
# The first word of addresses like careers@, jobs@ or talent.team@.
HIRING_WORDS = {
    "careers", "career", "jobs", "job", "talent", "recruiting", "recruitment", "recruiter", "recruiters",
    "hr", "people", "hiring", "join", "joinus", "apply",
}
RECRUITING = re.compile(r"\b(recruit\w*|talent|sourcer|sourcing|hiring|hr|people partner)\b", re.IGNORECASE)
HIRING_CONTEXT = re.compile(
    r"\b(recruit\w*|talent|sourcer|sourcing|hiring|hr|people partner|careers?|job opportunities|vacanc(?:y|ies)"
    r"|apply|r[eé]sum[eé]s?|cvs?)\b",
    re.IGNORECASE,
)
NON_APPLICATION = re.compile(
    r"\b(?:fraud\w*|scams?|accommodations?|accessibility|disability|privacy|technical support|"
    r"press inquiries|media inquiries|do not (?:apply|send|email)|no (?:applications|resumes))\b", re.I,
)
UNRELATED_INBOX = re.compile(r"^(?:sales|info|marketing|press|media|accessibility|fraud|compliance)(?:[._+-]|@)", re.I)
PROFILE = re.compile(r"linkedin\.com/in/([^/?#]+)", re.IGNORECASE)
NAME_WORD = re.compile(r"[^\W\d_]+(?:[.'-][^\W\d_]*)*")
HIRING_PAGE = re.compile(r"career|recruit|talent|hiring|join|contact|people|team|jobs", re.IGNORECASE)
SEARCH_BLOCKED = re.compile(r"anomaly-modal|challenge-form|anomaly\.js|bots use DuckDuckGo", re.IGNORECASE)
PAGE_BLOCKED = re.compile(r"<title>\s*(?:access denied|just a moment|attention required)|cf-chl-|captcha-container", re.I)
MAILTO_LINK = re.compile(r"(<a\b[^>]*\bhref\s*=\s*['\"]mailto:([^'\"?>]+)[^>]*>.*?</a>)", re.I | re.S)


@dataclass
class Contact:
    address: str
    found: str
    confidence: str
    # The person behind the address, when it is known.
    name: str = ""


@dataclass
class Person:
    """Someone found by a web search, with the role their profile gives."""

    name: str
    role: str
    link: str


def post_addresses(job: Job) -> list[str]:
    """Addresses written in the job post, also when spelled out like jobs [at] acme [dot] com."""
    text = SPELLED_DOT.sub(".", SPELLED_AT.sub("@", job.description))
    return list(dict.fromkeys(address.lower() for address in EMAIL.findall(text)))


def post_contacts(job: Job) -> list[Contact]:
    return [Contact(address, "job post", STATED) for address in post_addresses(job) if for_hiring(address)]


def for_hiring(address: str) -> bool:
    local = re.sub(r"[^a-z]", "", address.split("@")[0])
    return not any(word in local for word in NOT_FOR_HIRING)


def company_domain(job: Job) -> str:
    """The company's own domain from the job link, the addresses in the post or its links. Empty when unsure."""
    urls = [job.url, *(f"https://{address.split('@')[1]}" for address in post_addresses(job))]
    urls += URL_IN_TEXT.findall(job.description)
    domains = {domain for url in urls if (domain := site_domain(url, job.company))}
    return domains.pop() if len(domains) == 1 else ""


def site_domain(url: str, company: str) -> str:
    """The domain of url when it is named like the company and is not an ATS or job board."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.username is not None or "\\" in parsed.netloc:
            return ""
        domain = registered_domain(parsed.hostname or "")
    except ValueError:
        return ""
    return domain if domain not in SHARED_SITES and named_like(domain, company) else ""


def named_like(domain: str, company: str) -> bool:
    """Match the full company name, allowing Acme HQ and legal suffixes."""
    label = domain.split(".")[0].lower().replace("-", "")
    name = company_words(company).replace(" ", "")
    return len(name) >= 3 and label in (name, name + "hq")


def company_words(company: str) -> str:
    """The company name in lower case without words like Inc or Ltd."""
    return " ".join(word for word in re.findall(r"[a-z0-9]+", company.lower()) if word not in LEGAL_WORDS)


def people_in(results: list[dict], company: str) -> list[Person]:
    """Recruiters at the company in LinkedIn results titled like "Jane Doe - Recruiter - Acme | LinkedIn"."""
    people = {}
    for result in results:
        url = result.get("url") or ""
        profile = PROFILE.search(url)
        person = person_in(result.get("title") or "", company, url) if profile else None
        if person:
            people.setdefault(profile.group(1).lower(), person)
    return list(people.values())


def person_in(title: str, company: str, link: str) -> Person | None:
    parts = re.split(r"\s+[-|]\s+", re.sub(r"\s*\|\s*LinkedIn\s*$", "", title, flags=re.IGNORECASE))
    # Credentials come after a comma, as in "Jane Doe, SHRM-CP".
    name = parts[0].split(",")[0].strip()
    words = name.split()
    if not 2 <= len(words) <= 4 or not all(NAME_WORD.fullmatch(word) for word in words):
        return None
    rest = " ".join(parts[1:])
    if not RECRUITING.search(rest) or not mentions(rest, company):
        return None
    return Person(name, parts[1], link)


def guesses(person: Person, domain: str) -> list[Contact]:
    """Likely addresses of a person at the company domain, like jane.doe@ and jdoe@."""
    words = plain_words(person.name)
    if not domain or len(words) < 2:
        return []
    first, last = words[0], words[-1]
    found = f"{person.name}, {person.role}"
    return [
        Contact(f"{local}@{domain}", found, GUESS, person.name)
        for local in (f"{first}.{last}", first, f"{first}{last}", f"{first[0]}{last}")
    ]


def plain_words(name: str) -> list[str]:
    """The words of a name in plain lower case letters, without accents, for building addresses."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return [word for word in (re.sub(r"[^a-z]", "", part) for part in plain.split()) if word]


def mentions(text: str, company: str) -> bool:
    """True when text names the whole company, so Acme Logistics is not Acme Robotics."""
    name = company_words(company)
    words = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
    return bool(name) and re.search(rf"\b{re.escape(name)}\b", words) is not None


def site_contacts(client, domain: str) -> list[Contact]:
    """Hiring addresses like careers@ on a few pages of the company's site. Pages that fail are skipped."""
    found = {}
    for page in SITE_PAGES:
        url = f"https://{domain}/{page}"
        try:
            text = client.get_text(url)
        except requests.HTTPError as exc:
            log.debug("Skipped %s: %s", url, exc)
            continue
        except requests.RequestException as exc:
            # A site that does not answer for one page will not answer for the others either.
            log.debug("Could not read %s: %s", url, exc)
            break
        for address in hiring_addresses(text, domain):
            found.setdefault(address, Contact(address, url, SITE))
    return list(found.values())


def hiring_addresses(page: str, domain: str) -> list[str]:
    addresses = dict.fromkeys(address.lower() for address in EMAIL.findall(html.unescape(page)))
    return [address for address in addresses if on_domain(address, domain) and is_hiring(address)]


def on_domain(address: str, domain: str) -> bool:
    host = address.split("@")[1]
    return host == domain or host.endswith(f".{domain}")


def is_hiring(address: str) -> bool:
    return re.split(r"[._+-]", address.split("@")[0])[0] in HIRING_WORDS


def search_links(company: str) -> list[tuple[str, str]]:
    """Searches for finding the right person yourself. They are only links, nothing is fetched."""
    web = f'"{company}" recruiter OR "talent acquisition" site:linkedin.com/in'
    return [
        ("Web search", "https://www.google.com/search?" + urlencode({"q": web}, quote_via=quote)),
        ("LinkedIn people search", "https://www.linkedin.com/search/results/people/?"
         + urlencode({"keywords": f"{company} recruiter"}, quote_via=quote)),
    ]


def surest_first(contacts: list[Contact]) -> list[Contact]:
    """Each address once: stated ones first, then the company site's, then guesses."""
    order = (STATED, SITE, GUESS)
    unique = {}
    for contact in sorted(contacts, key=lambda contact: order.index(contact.confidence)):
        unique.setdefault(contact.address.lower(), contact)
    return list(unique.values())


class _Links(HTMLParser):
    """The anchors of a public page, including nested text, without executing anything."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str, str]] = []
        self.anchor: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs = dict(attrs)
            self.anchor = {"href": attrs.get("href", ""), "class": attrs.get("class", ""), "parts": []}

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor["parts"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            self.links.append((self.anchor["href"], clean(" ".join(self.anchor["parts"])), self.anchor["class"]))
            self.anchor = None


class PublicSearchError(requests.RequestException):
    """A public search response needs human attention or a parser update."""


def duckduckgo_search(client, query: str, **options) -> list[dict]:
    """Read one public HTML results page. A challenge is reported, never worked around."""
    domains = options.get("include_domains") or []
    if domains:
        query += " (" + " OR ".join(f"site:{domain}" for domain in domains) + ")"
    page = client.get_text(DUCKDUCKGO_URL, params={"q": query})
    if SEARCH_BLOCKED.search(page):
        raise PublicSearchError("DuckDuckGo requested human verification; public search is paused")
    parser = _Links()
    parser.feed(page)
    found = []
    for href, title, classes in parser.links:
        if "result__a" not in classes.split():
            continue
        href = urljoin(DUCKDUCKGO_URL, href)
        params = parse_qs(urlparse(href).query)
        url = params.get("uddg", [href])[0]
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            continue
        if domains and not any(parsed.hostname == domain or parsed.hostname.endswith(f".{domain}")
                               for domain in domains):
            continue
        found.append({"title": title, "url": url, "content": ""})
    if not found and "result__a" not in page and not re.search(r"no results|no more results", page, re.I):
        raise PublicSearchError("DuckDuckGo returned an unrecognized search page; coverage is incomplete")
    return found[:max(1, min(20, int(options.get("max_results", 10))))]


def recruiting_links(page: str, base: str, domain: str) -> list[str]:
    """A few relevant links on the same company site, including nested careers paths."""
    parser = _Links()
    parser.feed(page)
    links = {}
    for href, title, _ in parser.links:
        url = urljoin(base, href)
        parsed = urlparse(url)
        if (parsed.scheme in ("http", "https") and registered_domain(parsed.hostname or "") == domain
                and HIRING_PAGE.search(f"{parsed.path} {title}") and not parsed.path.lower().endswith(
                    (".pdf", ".jpg", ".png", ".svg", ".zip", ".css", ".js"))):
            links.setdefault(parsed._replace(fragment="").geturl(), None)
    return list(links)[:MAX_LINKED_PAGES]


def published_contacts(page: str, url: str, company: str, domain: str, people: list[Person] = (),
                       *, job_post: bool = False) -> list[Contact]:
    """Published company emails with hiring context near the address; no pattern guesses."""
    # Preserve addresses in mailto links even when the visible anchor says only "Email Jane".
    page = MAILTO_LINK.sub(lambda match: match[1] + " " + unquote(html.unescape(match[2])), page)
    text = page if job_post else html_to_text(page)
    text = SPELLED_DOT.sub(".", SPELLED_AT.sub("@", unicodedata.normalize("NFKC", text)))
    official = job_post or registered_domain(urlparse(url).hostname or "") == domain
    found = []
    for match in EMAIL.finditer(text):
        address = match[0].lower()
        if not domain or not on_domain(address, domain) or not for_hiring(address) or UNRELATED_INBOX.match(address):
            continue
        # A fraud hotline or accommodation contact may share a paragraph with a real vacancy.
        before = re.split(r"[;\n]|[.!?]\s+", text[max(0, match.start() - 250):match.start()])[-1]
        after = re.split(r"[;\n]|[.!?]\s+", text[match.end():match.end() + 250], maxsplit=1)[0]
        context = EMAIL.sub("", before + " " + after)
        if NON_APPLICATION.search(context):
            continue
        person = next((person for person in people if person.name.lower() in context.lower()
                       and any(word in address.split("@")[0] for word in plain_words(person.name))), None)
        if ((official and is_hiring(address)) or
                (HIRING_CONTEXT.search(context) and (official or mentions(context, company) or person is not None))):
            found.append(Contact(address, "job post" if job_post else url, STATED if job_post else SITE,
                                 person.name if person else ""))
    return surest_first(found)


def tavily_search(client, key: str, query: str, **options) -> list[dict]:
    """The results of one Tavily search, each with a title, url and content."""
    reply = client.post_json(TAVILY_URL, {"query": query, **options}, headers={"Authorization": f"Bearer {key}"})
    return reply.get("results") or []


class Finder:
    """Finds who to write to about each job, reading each company's site and searching for it once a run."""

    def __init__(self, client, search_key: str = "", *, search_provider: str = "tavily",
                 include_guesses: bool = True, max_people: int = MAX_PEOPLE):
        self.client = client
        self.search_key = search_key
        self.search_provider = search_provider
        self.include_guesses = include_guesses
        self.max_people = max(1, min(20, int(max_people)))
        self.warnings: list[str] = []
        self.search_failed = False
        self.failed_hosts: set[str] = set()
        self.sites: dict[str, list[Contact]] = {}
        self.people: dict[str, list[Person]] = {}
        self.domains: dict[str, str] = {}
        self.pages: dict[str, str] = {}
        self.public: dict[str, list[Contact]] = {}
        self.lookups: dict[tuple, list[dict]] = {}
        self.page_requests: dict[str, set[str]] = {}

    def contacts(self, job: Job) -> list[Contact]:
        # A configured official site takes precedence over domains inferred from listing text.
        domain = self.domains.get(job.company.lower()) or company_domain(job) or self.searched_domain(job.company)
        found = (post_contacts(job) if self.include_guesses else
                 published_contacts(job.description, job.url, job.company, domain, job_post=True))
        if domain:
            if domain not in self.sites:
                self.sites[domain] = (site_contacts(self.client, domain) if self.include_guesses
                                      else self.company_contacts(job.company, domain))
            found += self.sites[domain]
            if self.include_guesses:
                for person in self.recruiters(job.company):
                    found += guesses(person, domain)
            else:
                found += self.public_contacts(job.company, domain)
        return surest_first(found)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
            log.warning(message)

    def read_page(self, url: str, company: str) -> str:
        """Cache public reads and keep a bounded number per company."""
        if url in self.pages:
            return self.pages[url]
        host = urlparse(url).hostname or ""
        if host in self.failed_hosts:
            return ""
        requested = self.page_requests.setdefault(company.lower(), set())
        if len(requested) >= MAX_PUBLIC_PAGES:
            self.warn(f"Public contact lookup for {company} reached its {MAX_PUBLIC_PAGES}-page limit; "
                      "the contact list may be incomplete")
            return ""
        requested.add(url)
        try:
            self.pages[url] = self.client.get_text(url)
            if PAGE_BLOCKED.search(self.pages[url]):
                self.warn(f"{url} requested human verification; its recruiting contacts could not be verified")
                self.failed_hosts.add(host)
                self.pages[url] = ""
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status not in (404, 410):
                self.warn(f"Could not verify recruiting contacts at {url}: {describe(exc)}")
            if status in (401, 403, 429):
                self.failed_hosts.add(host)
            self.pages[url] = ""
        except requests.RequestException as exc:
            self.warn(f"Could not verify recruiting contacts at {url}: {describe(exc)}")
            self.failed_hosts.add(host)
            self.pages[url] = ""
        return self.pages[url]

    def company_contacts(self, company: str, domain: str) -> list[Contact]:
        people = self.recruiters(company)
        found = []
        urls = [f"https://{domain}/{path}" for path in SITE_PAGES]
        for url in urls:
            page = self.read_page(url, company)
            found += published_contacts(page, url, company, domain, people)
            # A home page may link to /company/careers rather than /careers.
            for link in recruiting_links(page, url, domain):
                if link not in urls and len(urls) < len(SITE_PAGES) + MAX_LINKED_PAGES:
                    urls.append(link)
        return surest_first(found)

    def public_contacts(self, company: str, domain: str) -> list[Contact]:
        """Read relevant public search hits once per company, preserving each source URL."""
        key = company.lower()
        if key not in self.public:
            people = self.recruiters(company)
            results = self.search(f'"{company}" (recruiter OR "talent acquisition" OR careers) email', max_results=10)
            found = []
            for result in results:
                url = result.get("url") or ""
                parsed = urlparse(url)
                if parsed.scheme not in ("https", "http") or not parsed.hostname:
                    continue
                summary = f"{result.get('title') or ''} {result.get('content') or ''}"
                official = registered_domain(parsed.hostname) == domain
                if not official and not (mentions(summary, company) and RECRUITING.search(summary)):
                    continue
                page = self.read_page(url, company)
                found += published_contacts(page, url, company, domain, people)
            self.public[key] = surest_first(found)
        return self.public[key]

    def searched_domain(self, company: str) -> str:
        """The company's own domain from a web search, for jobs that do not give it."""
        key = company.lower()
        if key not in self.domains:
            results = self.search(f"{company} official website", max_results=5)
            domains = (site_domain(result.get("url") or "", company) for result in results)
            self.domains[key] = next((domain for domain in domains if domain), "")
        return self.domains[key]

    def recruiters(self, company: str) -> list[Person]:
        """Recruiters at the company found by a web search, when there is a search key."""
        key = company.lower()
        if key not in self.people:
            results = self.search(f'{company} recruiter OR "talent acquisition"', include_domains=["linkedin.com"],
                                  max_results=10)
            self.people[key] = people_in(results, company)[:self.max_people]
        return self.people[key]

    def search(self, query: str, **options) -> list[dict]:
        if (self.search_failed or self.search_provider in ("", "none")
                or (self.search_provider == "tavily" and not self.search_key)):
            return []
        key = (query, tuple(sorted((name, str(value)) for name, value in options.items())))
        if key in self.lookups:
            return self.lookups[key]
        try:
            if self.search_provider == "duckduckgo":
                results = duckduckgo_search(self.client, query, **options)
            elif self.search_provider == "tavily":
                results = tavily_search(self.client, self.search_key, query, **options)
            else:
                raise ValueError(f"Unknown public search provider: {self.search_provider}")
            self.lookups[key] = results
            return results
        except requests.RequestException as exc:
            detail = str(exc) if isinstance(exc, PublicSearchError) else describe(exc)
            self.warn(f"The recruiter search failed; public contact coverage is incomplete: {detail}")
            # A wrong key or a used up plan fails the same way for every company.
            self.search_failed = True
            self.search_key = ""
            return []
