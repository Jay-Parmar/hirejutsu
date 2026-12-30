"""Optional daily review and application targets."""

from datetime import datetime, time, timezone

from ...app import App
from ...config import CONFIG_NAME, init_home
from ...models import Match
from ...store import Store
from ...yamlfile import update_file
from ..routes import ApiError, Request, route

TARGETS = ("reviews", "applications")
MAX_TARGET = 1000


def valid(value) -> bool:
    return type(value) is int and 0 <= value <= MAX_TARGET


def submitted_today(store: Store, now: datetime) -> int:
    """Count dated submissions on current attempts, including jobs outside today's picks."""
    midnight = datetime.combine(now.astimezone().date(), time.min).astimezone(timezone.utc)
    return store.conn.execute("""
        SELECT COUNT(*) FROM events AS sent
        WHERE sent.status = 'applied' AND sent.at BETWEEN ? AND ?
        AND NOT EXISTS (
            SELECT 1 FROM events AS later
            WHERE later.job_id = sent.job_id AND later.id > sent.id
            AND later.status IN ('new', 'saved', 'skipped', 'applied')
        )
    """, (midnight.isoformat(), now.astimezone(timezone.utc).isoformat())).fetchone()[0]


def progress(app: App, picks: list[Match], now: datetime, *, active_only: bool = False) -> dict | None:
    """Use the same open picks and decisions as the Today progress bar."""
    configured = app.config.section("goals")
    targets = {key: configured[key] if valid(configured.get(key)) else 0 for key in TARGETS}
    if active_only and not any(targets.values()):
        return None
    return {
        "targets": targets,
        "maximum": MAX_TARGET,
        "reviews": sum(match.job.closed_at is None and match.job.status != "new" for match in picks),
        "applications": submitted_today(app.store, now),
    }


@route("POST", "/api/goals")
def save(request: Request) -> dict:
    """Save only the two daily targets. A zero turns a target off."""
    if set(request.body) != set(TARGETS) or not all(valid(value) for value in request.body.values()):
        raise ApiError(f"Enter whole numbers from 0 to {MAX_TARGET} for both daily goals.")
    app = request.app
    init_home(app.home)
    update_file(app.home / CONFIG_NAME, {("goals", key): request.body[key] for key in TARGETS})
    return {"targets": request.body}
