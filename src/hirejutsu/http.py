"""HTTP client shared by all sources."""

import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__

# per_second is the most requests a second sent to one site. Sites flag clients that ask faster.
DEFAULTS = {"timeout": 20, "retries": 2, "user_agent": "", "per_second": 2}
TOO_MANY_REQUESTS = 429
# Seconds before a refused request is tried again, when the site names no wait.
RETRY_WAIT = 2
# The longest wait a site may ask for before a request is tried again. Rate limits can ask for a day,
# and one board must not hold up the whole fetch for that long.
MAX_RETRY_AFTER = 60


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


class Client:
    """Small wrapper around requests with retries and one session per thread."""

    def __init__(self, timeout: float = 20, retries: int = 2, user_agent: str = "", per_second: float = 2):
        self.timeout = timeout
        self.retries = retries
        self.user_agent = user_agent or f"hirejutsu/{__version__}"
        self.throttle = Throttle(per_second)
        self.sleep = time.sleep
        self._local = threading.local()

    @classmethod
    def from_settings(cls, settings: dict) -> "Client":
        return cls(timeout=settings["timeout"], retries=settings["retries"], user_agent=settings["user_agent"],
                   per_second=settings["per_second"])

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
        site = urlsplit(url).netloc.lower()
        for attempt in range(self.retries + 1):
            self.throttle.wait(site)
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            if response.status_code != TOO_MANY_REQUESTS:
                break
            wait = asked_wait(response)
            wait = RETRY_WAIT if wait is None else wait
            if attempt == self.retries or wait > MAX_RETRY_AFTER:
                break
            self.sleep(wait)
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
