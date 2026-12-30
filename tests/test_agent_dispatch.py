"""A local writer receives only the batch it can draft."""

import json
import sys
import time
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


def assert_released(app):
    assert not app.store.conn.execute("SELECT * FROM writing_claims").fetchall()
    assert not app.store.conn.execute("SELECT * FROM writing_drafts").fetchall()


def test_local_writer_stays_idle_after_first_draft(app, capsys, monkeypatch):
    assert dispatch(app.home, capsys, WRITER, "--context") == {"drafted": 1}
    saved, = writing.review(app, 1)["fields"]
    assert saved["text"] == "A suggestion." and not saved["approved"]
    monkeypatch.setattr(agent_dispatch, "writer_process", lambda *a, **kw: pytest.fail("started writer"))
    assert dispatch(app.home, capsys, WRITER) is None


@pytest.mark.parametrize("script, error", [
    ("raise ValueError('private')", "writer_failed"),
    ("print('private')", "invalid_writer_reply"),
    ("print('[]')", "incomplete_writer_reply"),
    ("print('[{\"ref\":9,\"text\":\"private\"}]')", "invalid_writer_reply"),
    ("print('[{\"ref\":1,\"text\":\"private\",\"approve\":true}]')", "invalid_writer_reply"),
    (r"""print(r'[{"ref":1,"text":"\ud800"}]')""", "invalid_answer"),
    ("print('x'*1025)", "drafts_too_large"),
    ("import time; print('x' * 5000, flush=True); time.sleep(10)", "drafts_too_large"),
    ("import time; time.sleep(10)", "writer_timeout"),
    ("import os, time; os.close(1); time.sleep(10)", "writer_timeout"),
])
def test_writer_failure_releases_the_claim_and_saves_nothing(app, capsys, script, error):
    timeout = "1" if error == "writer_timeout" else "3"
    result = dispatch(app.home, capsys, script, "--max-bytes", "1024", "--timeout", timeout, code=1)
    assert result == {"error": error}
    assert_released(app)


def test_timeout_covers_a_writer_that_never_reads_a_large_request(app, capsys, monkeypatch):
    request = agent_dispatch.request

    def large_request(page):
        page["jobs"][0]["context"] = {"bullets": ["private" * 100_000]}
        return request(page)

    monkeypatch.setattr(agent_dispatch, "request", large_request)
    start = time.monotonic()
    result = dispatch(app.home, capsys, "import time; time.sleep(10)", "--timeout", "1", code=1)
    assert time.monotonic() - start < 5
    assert result == {"error": "writer_timeout"}
    assert_released(app)


@pytest.mark.parametrize("noisy, error", [(False, "writer_timeout"), (True, "drafts_too_large")])
def test_failed_wrapper_does_not_leave_a_writer_running(app, capsys, noisy, error):
    started = app.home / "started"
    survived = app.home / "survived"
    child = f"""
import pathlib, time
pathlib.Path({str(started)!r}).touch()
if {noisy}:
    print("x" * 5000, flush=True)
time.sleep(2)
pathlib.Path({str(survived)!r}).touch()
"""
    wrapper = f"""
import subprocess, sys
subprocess.Popen([sys.executable, "-c", {child!r}])
"""
    result = dispatch(app.home, capsys, wrapper, "--timeout", "1", "--max-bytes", "1024", code=1)
    assert result == {"error": error}
    assert started.exists()
    assert_released(app)
    time.sleep(2.2)
    assert not survived.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job assignment")
def test_writer_cannot_start_outside_the_job(app, capsys, monkeypatch):
    from hirejutsu import _writer_windows

    marker = app.home / "started"
    monkeypatch.setattr(_writer_windows.kernel, "AssignProcessToJobObject", lambda job, process: False)
    script = f"import pathlib; pathlib.Path({str(marker)!r}).touch()"
    assert dispatch(app.home, capsys, script, code=1) == {"error": "writer_unavailable"}
    assert not marker.exists()
    assert_released(app)


@pytest.mark.parametrize("text", ["'a' * (limit + 1)", "'a' * (limit - 1) + chr(0x1f600)"])
def test_shortened_field_limit_applies_even_to_small_replies(app, capsys, text):
    script = f"""
import json, sys
field = json.load(sys.stdin)["jobs"][0]["fields"][0]
limit = field["limit"]
assert 0 < limit < 39
print(json.dumps([{{"ref": field["ref"], "text": {text}}}]))
"""
    result = dispatch(app.home, capsys, script, "--max-bytes", "240", code=1)
    assert result == {"error": "answer_too_long"}
    assert_released(app)


def test_reply_can_use_the_full_field_and_byte_limits(app, capsys):
    script = """
import json, sys
field = json.load(sys.stdin)["jobs"][0]["fields"][0]
text = "a" * (field["limit"] - 2) + chr(0x1f600)
reply = json.dumps([{"ref": field["ref"], "text": text}]).encode()
sys.stdout.buffer.write(reply.ljust(240))
"""
    assert dispatch(app.home, capsys, script, "--max-bytes", "240") == {"drafted": 1}


def test_writer_receives_only_available_fields(app, capsys):
    args = SimpleNamespace(id=1, claim=True, after=0, context=False)
    claimed = writing.pending(app, args)
    assert claimed["jobs"]
    assert dispatch(app.home, capsys, "raise ValueError()") is None
    assert writing.release_claims(app, claimed) == 1
