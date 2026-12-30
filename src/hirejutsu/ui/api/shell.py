"""What the page shell needs: the status area of the header, links that open in your own browser and Quit."""

import re
from datetime import datetime, timedelta

from ...desktop import open_url
from ...followups import unreviewed
from ...report import web_link
from ...saved_searches import unread
from ..routes import ApiError, Request, route

# What no web address has as it is: spaces, quotes and control characters. The program a link is handed to
# could read them as the end of the address and the start of something else.
NOT_IN_LINKS = re.compile(r'[\s"\x00-\x1f\x7f]')


@route("GET", "/api/status")
def status(request: Request) -> dict:
    """What the status area says, and how many of the day's picks are still new, for the count beside Today."""
    store, now = request.app.store, datetime.now().astimezone()
    left = len(unreviewed(store.picks(now.date())))
    data = {"fetched": fetched(store.last_refresh(), now), "left": left}
    if count := len(unread(store)):
        data["searches"] = count
    return data


@route("POST", "/api/open")
def open_link(request: Request) -> dict:
    """Open a web link in your own browser, where you are signed in to job sites, not in the app window."""
    url = request.text("url")
    # Only web links, as the system would also run a program or open a file given its path.
    if web_link(url) == "#" or NOT_IN_LINKS.search(url):
        raise ApiError("Only web links can be opened")
    open_url(url)
    return {}


@route("POST", "/api/quit")
def quit_app(request: Request) -> dict:
    """Stop the app, for the Quit item."""
    request.server.stop()
    return {}


def fetched(at: datetime | None, now: datetime) -> str:
    """When jobs were last fetched, like "Jobs fetched today at 09:02", or that they never were."""
    if at is None:
        return "No jobs fetched yet"
    at = at.astimezone()
    if at.date() == now.date():
        day = "today"
    elif at.date() == now.date() - timedelta(days=1):
        day = "yesterday"
    else:
        day = f"on {at.day} {at:%B}"
    return f"Jobs fetched {day} at {at:%H:%M}"
