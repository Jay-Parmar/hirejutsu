"""Shared input limits for agent commands."""

from argparse import ArgumentTypeError

from .commands.applications import parse_job_id as job_id


class AgentError(Exception):
    """A short error code safe to return to an agent."""


def positive(value: str) -> int:
    number = job_id(value)
    if number > 1_000_000:
        raise ArgumentTypeError("page too large")
    return number


def pagination(parser, cursor) -> None:
    pages = parser.add_mutually_exclusive_group()
    pages.add_argument("--page", type=positive, default=1, help="page number for an unchanged list")
    pages.add_argument("--after", type=cursor, metavar="CURSOR", help="0 to start, then use next_after")


def short(text: str, limit: int) -> str:
    value = " ".join(text.split())
    return value if len(value) <= limit else value[:limit - 3] + "..."
