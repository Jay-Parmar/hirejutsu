"""Local model counters, grouped by day and task."""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from .store import Store


@dataclass
class Call:
    store: Store | None
    task: str
    chars: int
    failed: bool = True
    metered: bool = False
    inputs: int = 0
    outputs: int = 0

    def success(self, reported: dict) -> None:
        self.failed = False
        if not isinstance(reported, dict):
            return
        inputs = reported.get("input_tokens", reported.get("prompt_tokens"))
        outputs = reported.get("output_tokens", reported.get("completion_tokens"))
        if all(type(count) is int and 0 <= count < 2**31 for count in (inputs, outputs)):
            self.metered = True
            self.inputs, self.outputs = inputs, outputs

    def record(self) -> None:
        if self.store is not None:
            _add(self.store, self.task, 1, int(self.failed), 0, self.chars, int(self.metered), self.inputs, self.outputs)


def reuse(store: Store, task: str, count: int = 1) -> None:
    _add(store, task, 0, 0, count, 0, 0, 0, 0)


def _add(store: Store, task: str, *counts: int) -> None:
    try:
        with store.conn:
            store.conn.execute("""
                INSERT INTO model_usage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(day, task) DO UPDATE SET
                    calls = calls + excluded.calls, failed = failed + excluded.failed,
                    reused = reused + excluded.reused, input_chars = input_chars + excluded.input_chars,
                    metered = metered + excluded.metered, input_tokens = input_tokens + excluded.input_tokens,
                    output_tokens = output_tokens + excluded.output_tokens
            """, (date.today().isoformat(), task, *counts))
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Could not save model usage")


def summary(store: Store) -> dict:
    since = date.today() - timedelta(days=29)
    rows = store.conn.execute("""
        SELECT task, SUM(calls) AS calls, SUM(failed) AS failed, SUM(reused) AS reused,
               SUM(input_chars) AS input_chars, SUM(metered) AS metered,
               SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens
        FROM model_usage WHERE day >= ? GROUP BY task ORDER BY task
    """, (since.isoformat(),))
    return {"days": 30, "tasks": [dict(row) for row in rows]}
