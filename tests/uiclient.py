"""The app's server on a test data folder, and requests to it like the ones the app window sends."""

import http.client
import json
import socket
import threading
from dataclasses import dataclass

from hirejutsu.ui.server import Server


@dataclass
class Response:
    status: int
    headers: http.client.HTTPMessage
    body: bytes

    @property
    def json(self):
        return json.loads(self.body)


class AppClient:
    """A running server, and a client that sends what the app window sends."""

    def __init__(self, home, routes=None):
        self.server = Server(home, 0, routes)
        # A short poll makes shutdown quick.
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        self.thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self.server.port}"

    def headers(self, method: str) -> dict:
        """The headers the app window sends: its cookie, and with a POST the token and the app's origin."""
        found = {"Host": self.host, "Cookie": f"{self.server.cookie}={self.server.token}"}
        if method == "POST":
            found.update({"X-Hirejutsu-Token": self.server.token, "Origin": f"http://{self.host}",
                          "Content-Type": "application/json"})
        return found

    def send(self, method: str, path: str, body=None, **changes) -> Response:
        """A request with the app window's headers, changed by changes. A change to None leaves that header out."""
        headers = self.headers(method)
        for name, value in changes.items():
            name = name.replace("_", "-")
            headers.pop(name, None)
            if value is not None:
                headers[name] = value
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            connection.request(method, path, data, headers)
            answer = connection.getresponse()
            return Response(answer.status, answer.headers, answer.read())
        finally:
            connection.close()

    def raw(self, data: bytes) -> bytes:
        """Send bytes as they are, for requests a normal client would not make, and read the whole answer."""
        with socket.create_connection(("127.0.0.1", self.server.port), timeout=30) as connection:
            connection.sendall(data)
            chunks = []
            while chunk := connection.recv(65536):
                chunks.append(chunk)
        return b"".join(chunks)

    def get(self, path: str):
        response = self.send("GET", path)
        assert response.status == 200, response.body
        return response.json

    def post(self, path: str, body=None):
        response = self.send("POST", path, {} if body is None else body)
        assert response.status == 200, response.body
        return response.json
