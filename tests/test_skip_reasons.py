from datetime import datetime, timezone

import pytest

from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands import track
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

NOW = datetime.now(timezone.utc)


def job(name, **kwargs):
    fields = {"title": f"Engineer {name}", "company": f"Company {name}", "url": f"https://x/{name}"}
    fields.update(kwargs)
    return Job("lever", name, **fields)


@pytest.fixture
def home(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job(name) for name in "abcdef"], NOW)
    return tmp_path


def hj(home, *args) -> int:
    return main(["--home", str(home), *args])


def notes(home, job_id) -> list[str]:
    with Store(home / "hirejutsu.db") as store:
        return [note for _, _, note in store.history(job_id) if note]


def status(home, job_id) -> str:
    with Store(home / "hirejutsu.db") as store:
        return store.get_job(job_id).status


def test_skip_keeps_the_reason_as_a_note(home):
    assert hj(home, "skip", "1", "2", "--reason", "too senior") == 0
    assert [status(home, job_id) for job_id in (1, 2)] == ["skipped", "skipped"]
    assert notes(home, 1) == notes(home, 2) == ["Skipped: too senior"]


def test_skip_keeps_a_note_and_a_reason_both(home):
    assert hj(home, "skip", "1", "--note", "saw it on LinkedIn", "--reason", " onsite ") == 0
    assert notes(home, 1) == ["saw it on LinkedIn", "Skipped: onsite"]


def test_skip_without_a_reason_adds_no_note(home):
    assert hj(home, "skip", "1", "--reason", "  ") == 0
    assert status(home, 1) == "skipped"
    assert notes(home, 1) == []


class Replies:
    """Stands in for input(): gives these replies in order, then the end of input, and keeps the prompts."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.replies:
            raise EOFError
        return self.replies.pop(0)


def review(home, ask, *job_ids) -> int:
    """Pick the jobs today and go through them with review."""
    with Store(home / "hirejutsu.db") as store:
        matches = [Match(store.get_job(job_id), 0.5) for job_id in job_ids]
        store.record_picks(datetime.now().astimezone().date(), matches)
    app = App(home)
    return track.review_picks(app, track.todays_picks(app.store), ask)


def test_review_asks_why_you_skip_a_pick(home):
    ask = Replies("s", "too senior", "s", "", "a")
    assert review(home, ask, 1, 2, 3) == 0
    assert ask.prompts[1] == "Reason (optional): "
    assert [status(home, job_id) for job_id in (1, 2, 3)] == ["skipped", "skipped", "applied"]
    assert notes(home, 1) == ["Skipped: too senior"]
    assert notes(home, 2) == notes(home, 3) == []


def test_review_skips_without_a_reason_at_the_end_of_input(home):
    assert review(home, Replies("s"), 1, 2) == 0
    assert (status(home, 1), notes(home, 1), status(home, 2)) == ("skipped", [], "new")
