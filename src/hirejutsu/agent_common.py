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


def short(text: str, limit: int) -> str:
    value = " ".join(text.split())
    return value if len(value) <= limit else value[:limit - 3] + "..."
