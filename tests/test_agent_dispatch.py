"""A local writer receives only the batch it can draft."""

import json
import sys
from types import SimpleNamespace

import pytest

from hirejutsu import agent_dispatch, writing
from hirejutsu.cli import main
from test_applications_command import home
from test_writing import app

WRITER = """
import json, sys
data = json.load(sys.stdin)
assert set(data) == {"jobs"}
job, = data["jobs"]
assert "context" in job
q, = job["fields"]
assert set(q) == {"ref", "limit", "label"}
assert q["label"] == "Why this role?"
print(json.dumps([{"ref": q["ref"], "text": "A suggestion."}]))
"""


def dispatch(home, capsys, writer, *args, code=0):
    assert main(["--home", str(home), "agent", "dispatch", *args, "--", sys.executable, "-c", writer]) == code
    out, err = capsys.readouterr()
    assert not err and "private" not in out
    return json.loads(out) if out else None


def test_local_writer_stays_idle_after_first_draft(app, capsys, monkeypatch):
    assert dispatch(app.home, capsys, WRITER, "--context") == {"drafted": 1}
    saved, = writing.review(app, 1)["fields"]
    assert saved["text"] == "A suggestion." and not saved["approved"]
    monkeypatch.setattr(agent_dispatch.subprocess, "run", lambda *a, **kw: pytest.fail("started writer"))
    assert dispatch(app.home, capsys, WRITER) is None


@pytest.mark.parametrize("script, error", [
    ("raise ValueError('private')", "writer_failed"),
    ("print('private')", "invalid_writer_reply"),
    ("print('[]')", "incomplete_writer_reply"),
    ("print('[{\"ref\":9,\"text\":\"private\"}]')", "invalid_writer_reply"),
    ("print('[{\"ref\":1,\"text\":\"private\",\"approve\":true}]')", "invalid_writer_reply"),
    ("print('x'*1025)", "drafts_too_large"),
    ("import time; time.sleep(10)", "writer_timeout"),
])
def test_writer_failure_releases_the_claim_and_saves_nothing(app, capsys, script, error):
    timeout = "1" if error == "writer_timeout" else "30"
    result = dispatch(app.home, capsys, script, "--max-bytes", "1024", "--timeout", timeout, code=1)
    assert result == {"error": error}
    assert not app.store.conn.execute("SELECT * FROM writing_claims").fetchall()
    assert not app.store.conn.execute("SELECT * FROM writing_drafts").fetchall()


def test_writer_receives_only_available_fields(app, capsys):
    args = SimpleNamespace(id=1, claim=True, after=0, context=False)
    claimed = writing.pending(app, args)
    assert claimed["jobs"]
    assert dispatch(app.home, capsys, "raise ValueError()") is None
    assert writing.release_claims(app, claimed) == 1
