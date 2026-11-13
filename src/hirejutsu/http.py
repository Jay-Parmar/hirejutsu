"""HTTP client shared by all sources."""

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__
from .errors import HirejutsuError

# per_second is the most requests a second sent to one site. Sites flag clients that ask faster.
DEFAULTS = {"timeout": 20, "retries": 2, "user_agent": "", "per_second": 2}
TOO_MANY_REQUESTS = 429
# Seconds before a refused request is tried again, when the site names no wait.
RETRY_WAIT = 2
# The longest wait a site may ask for before a request is tried again. Rate limits can ask for a day,
# and one board must not hold up the whole fetch for that long.
MAX_RETRY_AFTER = 60
# Seconds a site is left alone once it keeps refusing, when it asks for less or names no wait.
PAUSE = 15 * 60
# No site is left alone for longer than this, whatever it asks.
LONGEST_PAUSE = 2 * 24 * 3600
# The file in the data folder that lists the sites being left alone.
PAUSES_NAME = "paused-sites.json"

# Labels such as the co in acme.co.uk, below which companies register their names.
SECOND_LEVEL = {"ac", "co", "com", "edu", "gov", "net", "org"}

log = logging.getLogger(__name__)


def registered_domain(host: str) -> str:
    """The name a company registers, like acme.co.uk for careers.acme.co.uk."""
    labels = [label for label in host.lower().split(".") if label]
    size = 3 if len(labels) > 2 and labels[-2] in SECOND_LEVEL and len(labels[-1]) == 2 else 2
    return ".".join(labels[-size:]) if len(labels) >= size else ""


def site_of(url: str) -> str:
    """The site a URL is on, by its registered name, so all the boards on myworkdayjobs.com count as one site."""
    host = (urlsplit(url).hostname or "").lower()
    # An IP address or a bare name like localhost has no registered name.
    if host.rpartition(".")[2].isdigit():
        return host
    return registered_domain(host) or host


def asked_wait(response: requests.Response, now: datetime | None = None) -> float | None:
    """Seconds a site asks to wait in its Retry-After header, or None when it names no wait."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isdigit():
        return int(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - (now or datetime.now(timezone.utc))).total_seconds())


class Throttle:
    """Spaces out the requests to each site, so that all threads together stay under per_second."""

    def __init__(self, per_second: float, clock=time.monotonic, sleep=time.sleep):
        self.gap = 1 / per_second if per_second and per_second > 0 else 0.0
        self.clock = clock
        self.sleep = sleep
        self.free_at: dict[str, float] = {}
        self.lock = threading.Lock()

    def wait(self, site: str) -> None:
        """Hold the calling thread until it is its turn to ask the site."""
        if not self.gap:
            return
        with self.lock:
            now = self.clock()
            turn = max(now, self.free_at.get(site, now))
            self.free_at[site] = turn + self.gap
        if turn > now:
            self.sleep(turn - now)


class SitePaused(requests.RequestException):
    """A site asked hirejutsu to slow down, so nothing is sent to it until its pause is over."""

    def __init__(self, site: str, until: datetime):
        when = f"{until.astimezone():%d %b %H:%M}"
        super().__init__(f"{site} asked hirejutsu to slow down, so it is left alone until {when}")
        self.site = site
        self.until = until


class Pauses:
    """The sites that asked hirejutsu to slow down, and until when each one is left alone.

    With a path they are kept in that file, so that later runs leave those sites alone too.
    """

    def __init__(self, path: Path | None = None, now=None):
        self.path = path
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.lock = threading.Lock()
        self.until = self._saved()

    def add(self, site: str, seconds: float | None) -> datetime:
        """Leave the site alone for as long as it asked, within PAUSE and LONGEST_PAUSE. Returns until when."""
        until = self.now() + timedelta(seconds=min(max(seconds or 0, PAUSE), LONGEST_PAUSE))
        with self.lock:
            # Another run may have saved pauses of its own since this one read the file.
            self.until = self._running({**self._saved(), **self.until, site: until})
            self._save()
        return until

    def check(self, site: str) -> None:
        """Raise SitePaused while the site is being left alone."""
        until = self.until.get(site)
        if until and until > self.now():
            raise SitePaused(site, until)

    def current(self) -> dict[str, datetime]:
        """The sites being left alone now, by name, with until when."""
        return dict(sorted(self._running(self.until).items()))

    def _running(self, pauses: dict[str, datetime]) -> dict[str, datetime]:
        now = self.now()
        return {site: until for site, until in pauses.items() if until > now}

    def _saved(self) -> dict[str, datetime]:
        """The pauses in the file that are not over yet. A missing or broken file has none."""
        if self.path is None:
            return {}
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            return self._running({site: datetime.fromisoformat(until) for site, until in saved.items()})
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _save(self) -> None:
        if self.path is None:
            return
        text = json.dumps({site: until.isoformat() for site, until in sorted(self.until.items())}, indent=2)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            # The pause still holds for this run.
            log.warning("Could not save %s: %s", self.path, exc)


class Client:
    """Small wrapper around requests with retries and one session per thread."""

    def __init__(self, timeout: float = 20, retries: int = 2, user_agent: str = "", per_second: float = 2,
                 pauses: Path | None = None):
        self.timeout = timeout
        self.retries = retries
        self.user_agent = user_agent or f"hirejutsu/{__version__}"
        self.throttle = Throttle(per_second)
        self.pauses = Pauses(pauses)
        self.sleep = time.sleep
        self._local = threading.local()

    @classmethod
    def from_settings(cls, settings: dict, home: Path | None = None) -> "Client":
        """A client with the http settings. With the data folder, it remembers there which sites to leave alone."""
        per_second = settings["per_second"] or 0
        if not isinstance(per_second, (int, float)):
            raise HirejutsuError(f"http.per_second must be a number like 2, not {per_second!r}")
        return cls(timeout=settings["timeout"], retries=settings["retries"], user_agent=settings["user_agent"],
                   per_second=per_second, pauses=home / PAUSES_NAME if home else None)

    @property
    def session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers["User-Agent"] = self.user_agent
            # A refusal (429) is left to _send, which reads how long the site asks to wait.
            retry = Retry(
                total=self.retries,
                backoff_factor=1,
                status_forcelist=(500, 502, 503, 504),
                allowed_methods=None,
                respect_retry_after_header=False,
            )
            adapter = HTTPAdapter(max_retries=retry)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            self._local.session = session
        return session

    def _send(self, method: str, url: str, **kwargs) -> requests.Response:
        # A refusal stops the requests to that host. The pace is shared by every host of the site.
        host = urlsplit(url).netloc.lower()
        for attempt in range(self.retries + 1):
            self.pauses.check(host)
            self.throttle.wait(site_of(url))
            # Another thread may have been refused while this one waited its turn.
            self.pauses.check(host)
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            if response.status_code != TOO_MANY_REQUESTS:
                break
            wait = asked_wait(response)
            if attempt == self.retries or (wait or 0) > MAX_RETRY_AFTER:
                raise SitePaused(host, self.pauses.add(host, wait))
            self.sleep(RETRY_WAIT if wait is None else wait)
        response.raise_for_status()
        return response

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        return self._send("GET", url, params=params, headers=headers).json()

    def get_text(self, url: str, params: dict | None = None, headers: dict | None = None) -> str:
        return self._send("GET", url, params=params, headers=headers).text

    def get_bytes(self, url: str, params: dict | None = None, headers: dict | None = None) -> bytes:
        """The body as sent, for feeds whose text encoding is only declared inside them."""
        return self._send("GET", url, params=params, headers=headers).content

    def post_json(self, url: str, payload, headers: dict | None = None):
        return self._send("POST", url, json=payload, headers=headers).json()

    def post(self, url: str, json=None, data: bytes | None = None, headers: dict | None = None) -> str:
        """POST for services that answer with plain text or nothing at all."""
        return self._send("POST", url, json=json, data=data, headers=headers).text
