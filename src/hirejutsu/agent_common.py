"""Shared input limits for agent commands."""

import sqlite3
from argparse import ArgumentTypeError

from .commands.applications import parse_job_id as job_id
from .errors import ConfigError, HirejutsuError


class AgentError(Exception):
    """A short error code safe to return to an agent."""


def invoke(action, *args) -> dict:
    """Return safe error codes for commands and scheduled work."""
    try:
        return action(*args)
    except AgentError as exc:
        return {"error": str(exc)}
    except (ConfigError, ValueError, TypeError):
        return {"error": "invalid_config"}
    except sqlite3.Error:
        return {"error": "storage_unavailable"}
    except OSError:
        return {"error": "files_unavailable"}
    except HirejutsuError:
        return {"error": "check_setup"}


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
