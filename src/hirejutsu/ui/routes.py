"""The app's API: which handler answers each method and path."""

import re
from dataclasses import dataclass
from typing import Callable

from ..app import App
from ..errors import HirejutsuError

# A value in a path, like <key>, or <int:id> for a number.
VALUE = re.compile(r"<(int:)?(\w+)>")
# At most 18 digits, as a longer number is no id the database can hold.
NUMBER = "[0-9]{1,18}"
PART = "[^/]+"


class ApiError(HirejutsuError):
    """An error to show in the app, with the HTTP status it is sent with."""

    status = 400


class NotFound(ApiError):
    status = 404


class NotAllowed(ApiError):
    status = 405


@dataclass
class Request:
    """What a handler gets: the App for this request, the values in its path and query, and the JSON it sent."""

    app: App
    params: dict
    query: dict
    body: dict
    # The server, for the routes that stop it.
    server: object = None

    def text(self, name: str) -> str:
        """A text field of the JSON body, or "" when it is missing."""
        value = self.body.get(name, "")
        if not isinstance(value, str):
            raise ApiError(f"{name} must be text")
        return value


@dataclass
class Route:
    method: str
    pattern: re.Pattern
    # The values in the path that are numbers.
    numbers: set[str]
    handler: Callable


class Routes:
    """The handler for each method and path."""

    def __init__(self):
        self.routes: list[Route] = []

    def route(self, method: str, path: str):
        """Make a function the handler for the method and path, like route("GET", "/api/jobs/<int:id>")."""
        def add(handler: Callable) -> Callable:
            pattern, numbers = compile_path(path)
            self.routes.append(Route(method, pattern, numbers, handler))
            return handler
        return add

    def find(self, method: str, path: str) -> tuple[Callable, dict]:
        """The handler for a request and the values in its path."""
        known = False
        for route in self.routes:
            found = route.pattern.fullmatch(path)
            if found and route.method == method:
                values = {name: int(value) if name in route.numbers else value
                          for name, value in found.groupdict().items()}
                return route.handler, values
            known = known or bool(found)
        if known:
            raise NotAllowed(f"{method} is not allowed here")
        raise NotFound(f"Nothing at {path}")


def compile_path(path: str) -> tuple[re.Pattern, set[str]]:
    """A path like /api/jobs/<int:id> as a pattern that captures each value, and the values that are numbers."""
    pattern, numbers, end = "", set(), 0
    for found in VALUE.finditer(path):
        number, name = found.groups()
        pattern += re.escape(path[end:found.start()]) + f"(?P<{name}>{NUMBER if number else PART})"
        if number:
            numbers.add(name)
        end = found.end()
    return re.compile(pattern + re.escape(path[end:])), numbers


ROUTES = Routes()
route = ROUTES.route
