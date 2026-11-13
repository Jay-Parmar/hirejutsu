"""The local web server behind the app window, and the rules that keep it to that window."""

import json
import logging
import re
import secrets
import socket
import threading
from contextlib import contextmanager
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qsl, urlsplit

from ..app import App
from ..config import Config
from ..errors import ConfigError, HirejutsuError
from ..store import Store
from . import api
from .files import Files
from .routes import ApiError, NotAllowed, NotFound, Request, Routes
from .tasks import Tasks

log = logging.getLogger(__name__)

UI_DEFAULTS = {"port": 8765}
HOST = "127.0.0.1"
# How many ports, from the one asked for, to try before giving up.
PORTS_TO_TRY = 20
# The largest body a request may send, in bytes.
MAX_BODY = 1_000_000
# A resume chosen in the setup may be up to 5 MB, which as base64 text is a third longer.
MAX_UPLOAD = 7_000_000
UPLOADS = ("/api/setup/resume",)
SIGN_IN = "Open the app with hirejutsu ui"
STATIC = Path(__file__).parent / "static"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}
# A front end file is lower case names of folders and a file with one extension, so no path leads elsewhere.
FILE = re.compile(r"/(?:[a-z0-9_-]+/)*[a-z0-9_-]+\.[a-z]+")
# The page loads only the app's own files and no other site may show it in a frame.
POLICY = "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


class Forbidden(ApiError):
    status = 403


class TooBig(ApiError):
    status = 413


class Server(ThreadingHTTPServer):
    """The app's server, which only listens on this computer, and the session token of this start."""

    daemon_threads = True
    # Windows lets two servers that reuse addresses share a port, so binding a taken port has to fail instead.
    allow_reuse_address = False
    # Windows refuses a connection once 5 wait, and the window opens 6 at a time to load its scripts.
    request_queue_size = 64

    def __init__(self, home: Path, port: int, routes: Routes | None = None):
        super().__init__((HOST, port), Handler)
        self.home = home
        self.routes = routes or api.routes()
        self.token = secrets.token_urlsafe(32)
        self.tasks = Tasks(home)
        self.files = Files()

    def server_bind(self) -> None:
        # On Windows, no other program can then listen on the app's port and see its requests.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def start_url(self) -> str:
        """The address the app window opens once, with the token that signs it in."""
        return f"http://{HOST}:{self.port}/?token={self.token}"

    @property
    def cookie(self) -> str:
        # Cookies are shared by every port of a host, so the name keeps one server's cookie from another's.
        return f"hirejutsu_{self.port}"

    def stop(self) -> None:
        """Stop serving once the request being answered is done."""
        threading.Thread(target=self.shutdown, daemon=True).start()

    def handle_error(self, request, client_address) -> None:
        """A request that broke off, like one from a window closed while it loaded, is only worth a debug line."""
        log.debug("A request from %s broke off", client_address, exc_info=True)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.answer("GET")

    def do_POST(self) -> None:
        self.answer("POST")

    def answer(self, method: str) -> None:
        try:
            body = self.read_body() if method == "POST" else b""
            self.check_host()
            url = urlsplit(self.path)
            query = dict(parse_qsl(url.query))
            if method == "GET" and url.path == "/" and "token" in query:
                return self.sign_in(query["token"])
            self.check_cookie()
            if method == "POST":
                self.check_change()
            if url.path.startswith("/api/"):
                self.send_json(200, self.call(method, url.path, query, body))
            elif method == "GET":
                self.send_file(url.path)
            else:
                raise NotAllowed(f"{method} is not allowed here")
        except ApiError as exc:
            self.send_json(exc.status, {"error": str(exc)})
        except HirejutsuError as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception:
            # The trace is for you, in the console or log, and never goes to the page.
            log.exception("The app failed on %s %s", method, urlsplit(self.path).path)
            self.send_json(500, {"error": "Something went wrong. See the console or log."})

    def read_body(self) -> bytes:
        """The whole body, read before answering so the connection closes cleanly whatever the answer is."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            raise ApiError("Bad Content-Length")
        if length > (MAX_UPLOAD if urlsplit(self.path).path in UPLOADS else MAX_BODY):
            raise TooBig("Too much data")
        return self.rfile.read(length)

    def check_host(self) -> None:
        """Refuse requests for any other host, which a site could send through DNS rebinding."""
        if self.headers.get("Host") not in (f"{HOST}:{self.server.port}", f"localhost:{self.server.port}"):
            raise Forbidden("Wrong host")

    def sign_in(self, token: str) -> None:
        """Keep the token from the start URL in a cookie that pages of other sites can't send or read."""
        if not same(token, self.server.token):
            raise Forbidden(SIGN_IN)
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", f"{self.server.cookie}={self.server.token}; HttpOnly; SameSite=Strict; Path=/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def check_cookie(self) -> None:
        """Refuse requests without the cookie of this start, which only the app window has."""
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        sent = cookies.get(self.server.cookie)
        if sent is None or not same(sent.value, self.server.token):
            raise Forbidden(SIGN_IN)

    def check_change(self) -> None:
        """Refuse a change unless it has the token in a header and comes from the app's own page.

        A page of another site can't set the header without asking first, which the server never allows.
        """
        token = self.headers.get("X-Hirejutsu-Token", "")
        if not same(token, self.server.token) or self.headers.get("Origin") != f"http://{self.headers['Host']}":
            raise Forbidden("Changes must come from the app")

    def call(self, method: str, path: str, query: dict, body: bytes):
        """What the API route of the request answers."""
        handler, values = self.server.routes.find(method, path)
        data = json_object(body) if method == "POST" else {}
        with request_app(self.server.home) as app:
            return handler(Request(app, values, query, data, self.server))

    def send_file(self, path: str) -> None:
        """The page, with the session token for the requests it makes, or another front end file."""
        if path in ("/", "/index.html"):
            page = Template((STATIC / "index.html").read_text(encoding="utf-8")).substitute(token=self.server.token)
            return self.send_body(200, page.encode("utf-8"), TYPES[".html"])
        file = static_file(path)
        if file is None:
            raise NotFound("Not found")
        self.send_body(200, file.read_bytes(), TYPES[file.suffix])

    def send_json(self, status: int, data) -> None:
        self.send_body(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def send_body(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """The errors the base class sends, like for a method the app doesn't use, as short JSON too."""
        self.close_connection = True
        self.send_json(code, {"error": message or HTTPStatus(code).phrase})

    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:
        log.debug(format, *args)


def load_settings(config: Config) -> dict:
    """The ui section of the config, with a port a program can listen on."""
    settings = config.section("ui", UI_DEFAULTS)
    port = settings["port"]
    # In YAML true is a number too.
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError("ui.port must be a number from 1 to 65535")
    return settings


def start(home: Path, port: int, routes: Routes | None = None) -> Server:
    """The app's server on the port, or on the next free one when it is taken."""
    if not 0 <= port <= 65535:
        raise HirejutsuError("The port must be a number from 1 to 65535")
    # Requests come several at a time and each opens the database. Two that found it new or out of date
    # would both try to bring it up to date, so that is done once, before any request.
    Store(Config({}, home).db_path).close()
    last = min(port + PORTS_TO_TRY, 65536)
    for candidate in range(port, last):
        try:
            return Server(home, candidate, routes)
        except OSError:
            continue
    raise HirejutsuError(f"No free port from {port} to {last - 1}. Choose another with --port.")


@contextmanager
def request_app(home: Path):
    """An App for one request. Each request runs in a thread of its own, and SQLite connections can't be shared."""
    app = App(home)
    try:
        yield app
    finally:
        if "store" in vars(app):
            app.store.close()


def static_file(path: str) -> Path | None:
    """The front end file at a URL path, or None when there is none or the path would lead out of its folder."""
    if not FILE.fullmatch(path):
        return None
    file = (STATIC / path[1:]).resolve()
    if STATIC.resolve() not in file.parents or file.suffix not in TYPES or not file.is_file():
        return None
    return file


def same(sent: str, token: str) -> bool:
    """True when sent is the token, compared in constant time so the time taken gives nothing away."""
    return secrets.compare_digest(sent.encode(), token.encode())


def json_object(body: bytes) -> dict:
    """A request body as a JSON object. An empty body is an empty object."""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ApiError("Send a JSON object")
    return data
