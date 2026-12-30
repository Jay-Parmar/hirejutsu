"""Local counters for model calls and application handoffs."""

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


def handoff(store: Store, portal: str, result: dict, seconds: float) -> None:
    """Count one browser attempt up to the first handoff, before human review."""
    try:
        with store.conn:
            store.conn.execute("""
                INSERT INTO form_usage VALUES (?, ?, ?, ?, 1, ?)
                ON CONFLICT(day, portal, status, reason) DO UPDATE SET
                    attempts = attempts + 1, seconds = seconds + excluded.seconds
            """, (date.today().isoformat(), portal, result["status"], result.get("reason", ""), seconds))
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Could not save application totals")


def forms(store: Store) -> dict:
    """Compare seven-day periods and group the last month's interventions."""
    today = date.today()
    rows = store.conn.execute("""
        SELECT portal, status, reason, SUM(attempts) AS attempts, SUM(seconds) AS seconds,
               SUM(CASE WHEN day >= ? THEN attempts ELSE 0 END) AS recent,
               SUM(CASE WHEN day BETWEEN ? AND ? THEN attempts ELSE 0 END) AS previous
        FROM form_usage WHERE day BETWEEN ? AND ? GROUP BY portal, status, reason
        ORDER BY portal, attempts DESC, reason
    """, tuple((today - timedelta(days=n)).isoformat() for n in (6, 13, 7, 29, 0)))
    totals = {}
    issues = []
    weeks = [{"ready": 0, "runs": 0} for _ in range(2)]
    for portal, status, reason, attempts, seconds, recent, previous in rows:
        item = totals.setdefault(portal, {"portal": portal, "runs": 0, "ready": 0, "seconds": 0, "issue": ""})
        item["runs"] += attempts
        item["seconds"] += seconds
        ready = status == "ready_for_review"
        for week, count in zip(weeks, (recent, previous)):
            week["runs"] += count
            if ready:
                week["ready"] += count
        if ready:
            item["ready"] += attempts
        else:
            if not item["issue"]:
                item["issue"] = reason or status
            issues.append({"portal": portal, "reason": reason or status, "attempts": attempts})
    for item in totals.values():
        item["seconds"] = round(item["seconds"] / item["runs"], 1)
    issues.sort(key=lambda issue: -issue["attempts"])
    return {"portals": list(totals.values()), "weeks": weeks, "interventions": issues}
