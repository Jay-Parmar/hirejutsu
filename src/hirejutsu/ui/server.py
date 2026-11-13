"""The local web server behind the app window."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from ..app import App
from ..errors import HirejutsuError
from .routes import ROUTES, ApiError, Request, Routes

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
# The largest body a request may send, in bytes.
MAX_BODY = 1_000_000


class Forbidden(ApiError):
    status = 403


class TooBig(ApiError):
    status = 413


class Server(ThreadingHTTPServer):
    """The app's server, which only listens on this computer."""

    daemon_threads = True

    def __init__(self, home: Path, port: int, routes: Routes | None = None):
        super().__init__((HOST, port), Handler)
        self.home = home
        self.routes = routes or ROUTES

    @property
    def port(self) -> int:
        return self.server_address[1]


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
            handler, values = self.server.routes.find(method, url.path)
            data = json_object(body) if method == "POST" else {}
            request = Request(App(self.server.home), values, dict(parse_qsl(url.query)), data, self.server)
            self.send_json(200, handler(request))
        except ApiError as exc:
            self.send_json(exc.status, {"error": str(exc)})
        except HirejutsuError as exc:
            self.send_json(400, {"error": str(exc)})

    def check_host(self) -> None:
        """Refuse requests for any other host, which a site could send through DNS rebinding."""
        if self.headers.get("Host") not in (f"{HOST}:{self.server.port}", f"localhost:{self.server.port}"):
            raise Forbidden("Wrong host")

    def read_body(self) -> bytes:
        """The whole body, read before answering so the connection closes cleanly whatever the answer is."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            raise ApiError("Bad Content-Length")
        if length > MAX_BODY:
            raise TooBig("Too much data")
        return self.rfile.read(length)

    def send_json(self, status: int, data) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        log.debug(format, *args)


def json_object(body: bytes) -> dict:
    """A request body as a JSON object. An empty body is an empty object."""
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ApiError("Send a JSON object")
    return data
