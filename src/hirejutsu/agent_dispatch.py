"""Run one local writer only when a batch is available."""

import argparse
import json
import subprocess
import tempfile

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
            refs[ref] = {"job": row["job"], "rev": field["rev"], "claim": field["claim"]}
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
        batch.append({**refs.pop(ref), **answer})
    return batch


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
        with tempfile.TemporaryFile(dir=app.home) as output:
            try:
                completed = subprocess.run(command, input=payload, timeout=args.timeout,
                                           stdout=output, stderr=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                raise AgentError("writer_timeout") from None
            except OSError:
                raise AgentError("writer_unavailable") from None
            if completed.returncode:
                raise AgentError("writer_failed")
            budget = min(args.max_bytes, writing.MAX_DRAFT_BYTES)
            output.seek(0)
            raw = output.read(budget + 1)
            if len(raw) > budget:
                raise AgentError("drafts_too_large")
        batch = drafts(raw, refs)
        written = writing.save(app, batch)
        result = {"drafted": len(written)}
        if page.get("repeat_after_draft") or "next_after" in page:
            result["more"] = True
        return result
    finally:
        writing.release_claims(app, page)
