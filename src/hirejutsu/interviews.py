"""Interview rounds for the current application."""

from datetime import datetime, timezone

from .errors import HirejutsuError
from .store import Store


def upcoming(store: Store, *, job_id: int | None = None, now: datetime | None = None) -> list[dict]:
    """Keep rounds in the current attempt, even when a later application was backdated."""
    now = now or datetime.now(timezone.utc)
    rows = store.conn.execute(
        """
        SELECT r.event_id AS id, e.job_id, j.title, j.company, r.name AS round, r.starts_at, r.note
        FROM interview_rounds r JOIN events e ON e.id = r.event_id JOIN jobs j ON j.id = e.job_id
        WHERE r.cancelled_by IS NULL AND r.starts_at >= ? AND (? IS NULL OR e.job_id = ?)
          AND j.status = 'interview'
          AND NOT EXISTS (
              SELECT 1 FROM events later WHERE later.job_id = e.job_id AND later.id > e.id
                  AND later.status IS NOT NULL AND later.status <> 'interview'
          )
        ORDER BY r.starts_at, e.id
        """, (now.astimezone(timezone.utc).isoformat(), job_id, job_id)
    )
    return [{**row, "starts_at": datetime.fromisoformat(row["starts_at"]).astimezone().isoformat()} for row in rows]


def schedule(store: Store, job_id: int, name: str, starts_at: datetime, note: str = "",
             *, replaces: int | None = None) -> int:
    """Set the first interview status and keep later rounds as individual notes."""
    name, note = " ".join(name.split()), note.strip()
    if not 1 <= len(name) <= 100 or len(note) > 1000:
        raise HirejutsuError("Use a round name up to 100 characters and notes up to 1000 characters.")
    if not starts_at.tzinfo or starts_at <= datetime.now(timezone.utc) or not 1971 <= starts_at.year <= 9998:
        raise HirejutsuError("Choose a future interview date and time with a time zone.")
    local = starts_at.astimezone()
    text = f"Scheduled {name} for {local:%Y-%m-%d %H:%M %z}"
    if note:
        text += f"\n{note}"
    with store._write():
        job = store.get_job(job_id)
        if not job or job.status not in ("applied", "interview"):
            raise HirejutsuError("Schedule a round for an applied or interviewing job.")
        if replaces is not None:
            cancel(store, job_id, replaces)
        if any(datetime.fromisoformat(item["starts_at"]) == starts_at for item in upcoming(store, job_id=job_id)):
            raise HirejutsuError("This application already has an interview at that time.")
        if job.status == "applied":
            event = store.set_status(job.id, "interview", text)
        else:
            event = store.add_note(job.id, text)
        store.conn.execute(
            "INSERT INTO interview_rounds (event_id, name, starts_at, note) VALUES (?, ?, ?, ?)",
            (event, name, starts_at.astimezone(timezone.utc).isoformat(), note)
        )
        return event


def cancel(store: Store, job_id: int, event_id: int) -> None:
    """Remove a round from the schedule and retain its history."""
    with store._write():
        item = next((row for row in upcoming(store, job_id=job_id) if row["id"] == event_id), None)
        if not item:
            raise HirejutsuError("This round is no longer scheduled. Refresh the timeline.")
        start = datetime.fromisoformat(item["starts_at"])
        event = store.add_note(job_id, f"Cancelled {item['round']} on {start:%Y-%m-%d %H:%M %z}")
        store.conn.execute("UPDATE interview_rounds SET cancelled_by = ? WHERE event_id = ?", (event, event_id))
