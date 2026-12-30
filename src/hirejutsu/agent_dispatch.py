"""Run one local writer only when a batch is available."""

import argparse
import json
import os
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager, suppress

from . import writing
from .agent_common import AgentError, job_id, positive


def register(sub) -> None:
    parser = sub.add_parser("dispatch", help="give a trusted local writer one batch of unanswered questions")
    parser.add_argument("--job", type=job_id, dest="id")
    parser.add_argument("--context", action="store_true", help="include supporting examples")
    parser.add_argument("--timeout", type=positive, default=120, help="seconds to wait, up to 600")
    parser.add_argument("--max-bytes", type=positive, default=writing.MAX_DRAFT_BYTES)
    parser.add_argument("writer", nargs=argparse.REMAINDER, help="-- PROGRAM [ARG ...]")
    parser.set_defaults(action=dispatch, after=0, claim=True)


def request(page: dict) -> tuple[bytes, dict]:
    """Keep local claim tokens and form IDs out of the writer's input."""
    refs = {}
    jobs = []
    for row in page["jobs"]:
        fields = []
        for field in row["fields"]:
            ref = len(refs) + 1
            refs[ref] = {"job": row["job"], "rev": field["rev"], "claim": field["claim"],
                         "limit": field["limit"]}
            fields.append({"ref": ref, "label": field["label"], "limit": field["limit"]})
        job = {"fields": fields}
        if "context" in row:
            job["context"] = row["context"]
        jobs.append(job)
    return json.dumps({"jobs": jobs}, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n", refs


def drafts(raw: bytes, refs: dict) -> list[dict]:
    try:
        answers = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise AgentError("invalid_writer_reply") from None
    if not isinstance(answers, list) or len(answers) != len(refs):
        raise AgentError("incomplete_writer_reply")
    batch = []
    for answer in answers:
        if not isinstance(answer, dict) or set(answer) - {"ref", "text", "evidence"}:
            raise AgentError("invalid_writer_reply")
        ref = answer.pop("ref", None)
        if type(ref) is not int or ref not in refs:
            raise AgentError("invalid_writer_reply")
        local = refs.pop(ref)
        limit = local.pop("limit")
        text = answer.get("text")
        if not isinstance(text, str):
            raise AgentError("invalid_answer")
        try:
            units = len(text.strip().encode("utf-16-le")) // 2
        except UnicodeEncodeError:
            raise AgentError("invalid_answer") from None
        if units > limit:
            raise AgentError("answer_too_long")
        batch.append({**local, **answer})
    return batch


@contextmanager
def writer_process(command, source, sink):
    """Stop the writer and its children on timeout or overflow."""
    if os.name == "nt":
        from ._writer_windows import writer_process as windows_writer
        with windows_writer(command, source, sink) as wait:
            yield wait
        return

    writer = subprocess.Popen(command, stdin=source, stdout=sink, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    try:
        yield writer.wait
    finally:
        # Before wait reaps the session leader its group ID cannot be reused.
        if writer.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(writer.pid, signal.SIGKILL)
            writer.wait()


def run_writer(command, source, budget: int, timeout: int) -> bytes:
    """Read a bounded reply and wait for exit under one deadline."""
    read_fd, write_fd = os.pipe()
    raw = None

    def read_reply():
        nonlocal raw
        with os.fdopen(read_fd, "rb") as output:
            try:
                raw = output.read(budget + 1)
            except OSError:
                return

    reader = threading.Thread(target=read_reply, daemon=True)
    try:
        with os.fdopen(write_fd, "wb") as sink, writer_process(command, source, sink) as wait:
            sink.close()
            deadline = time.monotonic() + timeout
            reader.start()
            reader.join(max(0, deadline - time.monotonic()))
            if reader.is_alive():
                raise AgentError("writer_timeout")
            if raw is None:
                raise AgentError("writer_failed")
            if len(raw) > budget:
                raise AgentError("drafts_too_large")
            if wait(timeout=max(0, deadline - time.monotonic())):
                raise AgentError("writer_failed")
            return raw
    except subprocess.TimeoutExpired:
        raise AgentError("writer_timeout") from None
    except OSError:
        raise AgentError("writer_unavailable") from None
    finally:
        if reader.ident is None:
            os.close(read_fd)


def dispatch(app, args) -> dict:
    command = args.writer[1:] if args.writer[:1] == ["--"] else args.writer
    if not command:
        raise AgentError("writer_required")
    if args.timeout > 600:
        raise AgentError("invalid_timeout")
    page = writing.pending(app, args)
    if not page["jobs"]:
        return {}
    try:
        payload, refs = request(page)
        budget = min(args.max_bytes, writing.MAX_DRAFT_BYTES)
        # Writing a large request to a pipe can block past the timeout on Windows.
        with tempfile.TemporaryFile(dir=app.home) as source:
            source.write(payload)
            source.seek(0)
            raw = run_writer(command, source, budget, args.timeout)
        batch = drafts(raw, refs)
        written = writing.save(app, batch)
        result = {"drafted": len(written)}
        if page.get("repeat_after_draft") or "next_after" in page:
            result["more"] = True
        return result
    finally:
        writing.release_claims(app, page)
