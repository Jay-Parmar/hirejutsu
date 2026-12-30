"""Draft answers to open writing questions. Only the applicant can approve a write."""

import json
import re
import secrets
import sys
import time
import unicodedata
from collections import Counter
from dataclasses import asdict

from . import agent_jobs, agent_state
from .agent_common import AgentError, job_id, positive
from .app import App
from .applications import ApplicationBlocked, eligible_job, make_plan, revision, runner_lock
from .commands.applications import parse_cursor
from .errors import HirejutsuError
from .forms import CONSENT, QUESTIONS, settle
from .verified_application import Handoff, question, result, resume_fields

WRITING = re.compile(
    r"\b(why (?:us|this|our)|motivations?|project|accomplishment|achievement|cover letter|"
    r"(?:work|relevant|previous|professional|technical) experience|interest\w* in|good fit|great fit|"
    r"worked on|proud of|excites you|your work|your skills|your experience|"
    r"what experience do you have|"
    r"why (?:are you applying|did you apply|do you want to (?:join|work))|"
    r"(?:describe|tell us about|share) (?:a|an|one) (?:time|example|situation|challenge)|"
    r"(?:why|describe|tell us)\b.{0,70}\b(?:job|team|role|position|company|challenge|contribution))\b", re.I
)
# In a story prompt, "last year" can describe when a project happened.
NARRATIVE = re.compile(r"^\s*(?:(?:please|briefly)\s+)*(?:describe|tell us about|share|why|what)\b", re.I)
STORY_CONTEXT = re.compile(
    r"\b(?:last|past|next|previous|first|this)\s+(?:(?:\d+|few|several|two|three)\s+)?"
    r"(?:years?|months?|weeks?|days?)\b|"
    r"\b(?:conversion|error|failure|retention|success) rate\b|"
    r"\bwhat (?:relevant |technical |professional )?experience do you have\b", re.I
)
FACTUAL = re.compile(
    r"\b(how (?:many|much|long)|number of|years?|yrs?|months?|weeks?|days?|dates?|"
    r"when (?:did|does|can|will|was|is|are)|"
    r"mm[/.-]yyyy|links?|urls?|website|portfolio|https?|numeric|digits?|rate|rating|"
    r"yes(?:/| (?:or )?)no|do you have|have you ever|are you willing|where (?:is|are|do))\b|"
    r"^\s*are you interested in\b", re.I
)
MANUAL = re.compile(
    r"\b(salary|pay|gender|citizen\w*|visa|residen\w*|disabilit\w*|veteran\w*|race|ethnic\w*|"
    r"birthday|age|criminal|convict\w*|background check|clearance|sex\w*|religio\w*|notice|"
    r"compensation|sponsor\w*|authorization|passport|address|phone|email|password|sign\w*|"
    r"social security|ssn|birth\w*|dob|nationality|ethnicity|accept\w*|polic(?:y|ies)|name|"
    r"declar\w*|affirm\w*|bank|tax|legal|rights?|permit|employment history|personal data|"
    r"demographic\w*|relocat\w*|medical|health|identif\w*|diversity|equal opportunity)\b", re.I
)
PAGE = 5
FIELDS_PER_JOB = 5
CLAIM_SECONDS = 15 * 60
CONTEXT_VERSION = 1
# A JSON escape can take six bytes per UTF-16 unit, including each half of a surrogate pair.
ESCAPE_BYTES = 6
MAX_DRAFT_BYTES = 640 * 1024

# Only complete, generic experience prompts can share an answer.
EXPERIENCE = re.compile(
    r"(?:please )?(?:briefly )?(?:"
    r"(?:describe|tell us about|share) your (?:work|skills|(?:(?:work|relevant|technical|professional) )?experience)|"
    r"(?:describe|tell us about|share) (?:a|an|one|your) (?:recent |technical |challenging |past )?"
    r"(?:project|achievement|accomplishment|challenge)(?: you (?:worked on|led|built|overcame|are proud of))?|"
    r"(?:describe|tell us about|share) a time you (?:solved a (?:difficult )?problem|overcame a challenge)"
    r")"
)
PRIVATE_ANSWER = re.compile(
    r"@|https?://|www\.|(?:\d[ .()+-]*){7}|\b(?:ctc|aadhaar|pan card|passcode|api key|pronouns?|"
    r"eligible to work|available to start|i live in|i am based in|your|joining|join|apply|applying|"
    r"this (?:role|job|company|position)|interested in|excited (?:to|about)|great fit|good fit|"
    r"(?:want|love|like) to work|motivated by|mission|years? of experience)\b|"
    r"^(?:yes|no|true|false)\b"
)


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _reusable(text: str, company: str) -> bool:
    answer = _normalize(text)
    employer = _normalize(company)
    if not any(char.isalpha() for char in answer):
        return False
    return not (MANUAL.search(answer) or PRIVATE_ANSWER.search(answer) or re.search(CONSENT, answer)
                or (employer and re.search(rf"(?<!\w){re.escape(employer)}(?!\w)", answer)))


def writing_field(item: dict) -> bool:
    label = item.get("label", "")
    if item.get("kind") not in ("text", "textarea") or not item.get("id") or item.get("truncated"):
        return False
    if re.fullmatch(r"field-\d+", item["id"]):
        return False
    if item.get("options") or item.get("max_length") == 0 or not WRITING.search(label):
        return False
    request = STORY_CONTEXT.sub(" ", label) if NARRATIVE.search(label) else label
    if FACTUAL.search(request) or MANUAL.search(label) or re.search(CONSENT, label, re.I):
        return False
    return not any(re.search(pattern, label, re.I) for pattern in QUESTIONS.values())


def category(item: dict) -> str:
    """Explain who can handle an unanswered field."""
    label = item.get("label", "")
    if re.search(CONSENT, label, re.I):
        return "consent"
    if item.get("kind") in ("other", "file", "date") or item.get("truncated"):
        return "browser"
    if writing_field(item):
        return "writing"
    if any(re.search(pattern, label, re.I) for pattern in QUESTIONS.values()):
        return "profile"
    return "decision"


def question_types(result: dict) -> list[str]:
    """Only unique, unanswered required controls can receive a draft."""
    questions = result.get("questions", [])
    ids = Counter(q.get("id") for q in questions)
    missing = result.get("status") == "needs_input" and result.get("reason") == "required_fields"
    kinds = []
    for field in questions:
        kind = category(field)
        if kind == "writing" and (not missing or ids[field["id"]] != 1):
            kind = "browser"
        kinds.append(kind)
    return kinds


def _reviews(app, numbers: set[int] | None, after: int, *, pending_only: bool, updates: list | None = None):
    bank = None
    now = time.time()
    check = agent_state.PlanCheck(app)
    for job, record, session, drafted in app.store.writing_records(after, numbers):
        questions = record["result"].get("questions", [])
        items = [q for q, kind in zip(questions, question_types(record["result"])) if kind == "writing"]
        if not items or check.changes(job, record["plan"], record["document_stamps"]):
            continue
        if bank is None:
            bank = agent_jobs.answer_bank(app)
            # The order of skill groups affects which examples appear first.
            bank_revision = revision([CONTEXT_VERSION, list(bank.skills), asdict(bank)])
        context_revision = revision([bank_revision, job.company, job.title, job.description])
        if context_revision == record["context_revision"]:
            context = json.loads(record["context"])
        else:
            context = agent_jobs.examples_for(job, bank)
            if updates is not None:
                updates.append((job.id, context_revision, json.dumps(context),
                                record["encoded_plan"], session, record["context_revision"]))
        fields = []
        for item in items:
            key = revision([record["plan"], job.url, job.description, job.title, job.location, item, context])[:24]
            if pending_only and key in drafted:
                continue
            limit = min(4000, item.get("max_length", 4000))
            prompt = _normalize(item["label"]).rstrip(".?!")
            memory_key = memory_rev = None
            if EXPERIENCE.fullmatch(prompt) and check.applicant:
                memory_key = revision([check.applicant, bank_revision, prompt])
                saved = record["memory"].get(memory_key)
                if key not in drafted and saved and saved[1] <= limit:
                    memory_rev = saved[0]
                    if pending_only:
                        continue
            token = revision([session, key, memory_key, memory_rev] if memory_key else [session, key])[:24]
            claim_digest, expires = record["claims"].get(token, (None, 0))
            if expires <= now:
                claim_digest = None
            if pending_only and claim_digest:
                continue
            approved, answer_revision = drafted.get(key, (None, None))
            fields.append({"id": item["id"], "label": item["label"], "rev": token, "key": key,
                           "limit": limit, "memory_key": memory_key, "memory_rev": memory_rev,
                           "remembered": bool(memory_rev),
                           "approved": approved, "answer_revision": answer_revision, "claim_digest": claim_digest})
        if fields:
            yield {"job": job.id, "company": job.company, "context": context,
                   "running": record["running"], "fields": fields}


def ready_for_review(app) -> dict[str, list[str]]:
    """Fingerprint only suggestions still valid for an open question."""
    if not app.store.conn.execute(
        "SELECT 1 FROM writing_drafts WHERE approved = 0 UNION ALL SELECT 1 FROM writing_memory LIMIT 1"
    ).fetchone():
        return {}
    ready = {}
    for data in _reviews(app, None, 0, pending_only=False):
        items = [agent_state.digest([field["key"], field["answer_revision"], field["memory_rev"]])
                 for field in data["fields"] if field["approved"] == 0 or field["remembered"]]
        if items:
            ready[str(data["job"])] = sorted(items)
    return ready


def _runner_active(app: App) -> bool:
    """A crash can leave running set after the OS releases the lock."""
    try:
        with runner_lock(app.home):
            return False
    except ApplicationBlocked as exc:
        return exc.reason == "runner_busy"


def review(app, number: int, *, internal: bool = False) -> dict:
    data = next(_reviews(app, {number}, 0, pending_only=False), None)
    if not data:
        return {}
    del data["company"]
    data["running"] = data["running"] and _runner_active(app)
    rows = app.store.conn.execute("SELECT * FROM writing_drafts WHERE job_id = ?", (number,))
    saved = {row["revision"]: row for row in rows}
    keys = [field["memory_key"] for field in data["fields"] if field["remembered"]]
    suggestions = {}
    if keys:
        rows = app.store.conn.execute("""
            SELECT prompt_key, answer_revision, answer FROM writing_memory
            WHERE prompt_key IN (SELECT value FROM json_each(?))
        """, (json.dumps(keys),))
        suggestions = {(row["prompt_key"], row["answer_revision"]): row["answer"] for row in rows}
    for field in data["fields"]:
        del field["answer_revision"]
        del field["claim_digest"]
        memory_key = field.pop("memory_key")
        memory_rev = field.pop("memory_rev")
        if memory_key:
            field["can_remember"] = True
        field.pop("remembered")
        if row := saved.get(field["key"]):
            field.update(text=row["body"], evidence=json.loads(row["evidence"]),
                         approved=data["running"] and bool(row["approved"]))
        else:
            del field["approved"]
            if text := suggestions.get((memory_key, memory_rev)):
                field.update(text=text, remembered=True, approved=False)
        if not internal:
            del field["key"]
    return data


def forget(app, number: int, token: str) -> None:
    """Remove one suggestion if it is still the one the applicant saw."""
    with app.store.conn as conn:
        conn.execute("BEGIN IMMEDIATE")
        data = next(_reviews(app, {number}, 0, pending_only=False), {})
        field = next((f for f in data.get("fields", []) if f["rev"] == token and f["remembered"]), None)
        if not field:
            raise AgentError("stale_question")
        conn.execute("DELETE FROM writing_memory WHERE prompt_key = ?", (field["memory_key"],))


def register(sub) -> None:
    work = sub.add_parser("writing", help="unwritten custom questions, five applications at a time")
    work.add_argument("id", nargs="?", type=job_id)
    work.add_argument("--context", action="store_true", help="include supporting resume bullets")
    work.add_argument("--claim", action="store_true", help="reserve returned questions for 15 minutes")
    work.add_argument("--max-bytes", type=positive, default=MAX_DRAFT_BYTES,
                      help="limit the expected JSON draft reply in bytes")
    work.add_argument("--silent", action="store_true", help="print nothing when no questions need writing")
    work.add_argument("--after", type=parse_cursor, default=0)
    work.set_defaults(action=pending)
    draft = sub.add_parser("draft", help="read a JSON array of drafts on stdin for applicant review")
    draft.set_defaults(action=submit)


def pending(app, args) -> dict:
    claim = getattr(args, "claim", False)
    with app.store.conn as conn:
        if claim:
            conn.execute("BEGIN IMMEDIATE")
        updates = []
        page = _page(app, args, updates)
        _limit_replies(page, getattr(args, "max_bytes", MAX_DRAFT_BYTES))
        app.store.cache_writing_contexts(updates)
        if claim and page["jobs"]:
            now = int(time.time())
            conn.execute("DELETE FROM writing_claims WHERE expires <= ?", (now,))
            for job in page["jobs"]:
                for field in job["fields"]:
                    conn.execute("""
                        INSERT OR REPLACE INTO writing_claims (job_id, field, revision, claim_digest, expires)
                        VALUES (?, ?, ?, ?, ?)
                    """, (job["job"], field["id"], field["rev"], revision(field["claim"]), now + CLAIM_SECONDS))
        return page


def release_claims(app, page: dict) -> int:
    """Return unused questions to the queue after a writer stops."""
    with app.store.conn as conn:
        released = conn.executemany("""
            DELETE FROM writing_claims WHERE job_id = ? AND field = ? AND revision = ? AND claim_digest = ?
        """, ((job["job"], field["id"], field["rev"], revision(field["claim"]))
              for job in page["jobs"] for field in job["fields"] if "claim" in field))
        return released.rowcount


def _page(app, args, updates: list) -> dict:
    result = {"jobs": []}
    numbers = {args.id} if args.id is not None else None
    for data in _reviews(app, numbers, args.after, pending_only=True, updates=updates):
        fields = data["fields"]
        if len(result["jobs"]) == PAGE:
            if not result.get("repeat_after_draft"):
                result["next_after"] = result["jobs"][-1]["job"]
            break
        if len(fields) > FIELDS_PER_JOB:
            # Advancing the job cursor would lose the rest of this form.
            result["repeat_after_draft"] = True
        item = {"job": data["job"], "fields": [
            {key: field[key] for key in ("id", "label", "rev", "limit")} for field in fields[:FIELDS_PER_JOB]
        ]}
        if getattr(args, "claim", False):
            for field in item["fields"]:
                field["claim"] = secrets.token_urlsafe(16)
        if args.context:
            item["context"] = data["context"]
        result["jobs"].append(item)
    return result


def _limit_replies(page: dict, budget: int) -> None:
    """Reserve enough room for every returned answer, including all three evidence references."""
    remaining = min(MAX_DRAFT_BYTES, budget) - 2  # Optional final CRLF.
    for i, job in enumerate(page["jobs"]):
        for j, field in enumerate(job["fields"]):
            sample = {"job": job["job"], "rev": field["rev"], "text": "", "evidence": [1, 2, 3]}
            if "claim" in field:
                sample["claim"] = field["claim"]
            overhead = len(json.dumps(sample).encode("utf-8")) + 2  # Array brackets or comma and space.
            capacity = (remaining - overhead) // ESCAPE_BYTES
            if capacity < field["limit"]:
                if i or j:
                    del job["fields"][j:]
                    del page["jobs"][i + bool(j):]
                    page.pop("next_after", None)
                    page["repeat_after_draft"] = True
                    return
                if capacity < 1:
                    raise AgentError("draft_budget_too_small")
                field["limit"] = capacity
            remaining -= overhead + ESCAPE_BYTES * field["limit"]


def submit(app, args) -> dict:
    try:
        raw = getattr(sys.stdin, "buffer", sys.stdin).read(MAX_DRAFT_BYTES + 1)
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if len(raw) > MAX_DRAFT_BYTES:
            raise AgentError("drafts_too_large")
        batch = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, OSError, RecursionError):
        raise AgentError("invalid_drafts") from None
    if not isinstance(batch, list) or not 1 <= len(batch) <= PAGE * FIELDS_PER_JOB:
        raise AgentError("invalid_drafts")
    save(app, batch)
    return {"drafted": len(batch)}


def save(app, batch: list[dict], *, approve: bool = False, remember: bool = False) -> list[tuple[int, str]]:
    """Reject the whole batch if any field or supporting facts changed."""
    if type(remember) is not bool or (remember and (not approve or len(batch) != 1)):
        raise AgentError("invalid_draft")
    numbers = set()
    for draft in batch:
        if not isinstance(draft, dict) or set(draft) - {"job", "rev", "text", "evidence", "claim"}:
            raise AgentError("invalid_draft")
        if "claim" in draft and not isinstance(draft["claim"], str):
            raise AgentError("invalid_draft")
        job = draft.get("job")
        if type(job) is not int or not 0 < job < 2**63:
            raise AgentError("invalid_draft")
        numbers.add(job)
    conn = app.store.conn
    saved = []
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        updates = []
        forms = {data["job"]: data for data in _reviews(app, numbers, 0, pending_only=False, updates=updates)}
        app.store.cache_writing_contexts(updates)
        seen = set()
        for draft in batch:
            job = draft["job"]
            current = forms.get(job, {})
            field = next((f for f in current.get("fields", []) if f["rev"] == draft.get("rev")), None)
            if not field or field["approved"] or (job, field["rev"]) in seen:
                raise AgentError("stale_question")
            if field["remembered"] and not approve:
                raise AgentError("stale_question")
            if approve and (not current["running"] or not _runner_active(app)):
                raise AgentError("browser_closed")
            text = draft.get("text")
            if not isinstance(text, str) or not text.strip() or "\x00" in text:
                raise AgentError("invalid_answer")
            text = text.strip()
            try:
                length = len(text.encode("utf-16-le")) // 2
            except UnicodeEncodeError:
                raise AgentError("invalid_answer") from None
            if length > field["limit"]:
                raise AgentError("answer_too_long")
            evidence = draft.get("evidence", [])
            count = len(current["context"]["bullets"])
            if not isinstance(evidence, list) or any(type(i) is not int or not 1 <= i <= count for i in evidence):
                raise AgentError("invalid_evidence")
            seen.add((job, field["rev"]))
            sources = json.dumps(sorted(set(evidence)))
            answer_revision = revision([text, sources])
            if not approve and field["approved"] is not None:
                retry = answer_revision == field["answer_revision"]
                if field["answer_revision"] is None:
                    # Drafts saved before answer revisions have no digest.
                    retry = conn.execute("""
                        SELECT 1 FROM writing_drafts WHERE job_id = ? AND revision = ? AND body = ? AND evidence = ?
                    """, (job, field["key"], text, sources)).fetchone()
                if not retry:
                    raise AgentError("draft_conflict")
                continue
            claim = revision(draft["claim"]) if "claim" in draft else None
            if not approve and claim != field["claim_digest"]:
                raise AgentError("stale_claim")
            written = conn.execute("""
                INSERT INTO writing_drafts (job_id, field, revision, body, evidence, approved, answer_revision)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (job_id, field) DO UPDATE SET
                    revision = excluded.revision, body = excluded.body, answer_revision = excluded.answer_revision,
                    evidence = excluded.evidence, approved = excluded.approved
                WHERE writing_drafts.approved = 0
            """, (job, field["id"], field["key"], text, sources, int(approve), answer_revision))
            if not written.rowcount:
                raise AgentError("stale_question")
            if remember:
                if not field["memory_key"] or not _reusable(text, current["company"]):
                    raise AgentError("cannot_remember")
                conn.execute("""
                    INSERT OR REPLACE INTO writing_memory (prompt_key, answer_revision, answer, units)
                    VALUES (?, ?, ?, ?)
                """, (field["memory_key"], revision(text), text, length))
            conn.execute("DELETE FROM writing_claims WHERE job_id = ? AND field = ?", (job, field["id"]))
            saved.append((job, field["key"]))
    return saved


def apply_one(app, number: int, page) -> dict | None:
    """Consume an approval only in the live browser that received it."""
    row = app.store.conn.execute(
        "SELECT revision, body FROM writing_drafts WHERE job_id = ? AND approved = 1 LIMIT 1", (number,)
    ).fetchone()
    if row is None:
        return None
    current = App(app.home)
    try:
        with current.store:
            job = eligible_job(current, number)
            plan, _ = make_plan(current, job)
            record = current.store.application(number)
            if not record or not record["running"] or plan != record["plan"]:
                raise Handoff("plan_changed")
            data = review(current, number, internal=True)
            field = next((item for item in data.get("fields", []) if item["key"] == row["revision"]), None)
            if not field or not field.get("approved"):
                raise Handoff("form_changed")
            target = next(q for q in record["result"]["questions"] if q["id"] == field["id"])
    except (ApplicationBlocked, HirejutsuError, OSError):
        raise Handoff("plan_changed") from None

    fields = page.checked_fields(complete=True)
    found = [item for item in fields if question(item) == target]
    if len(found) != 1 or found[0] not in page.review_fields or found[0].input_type not in ("text", "textarea"):
        raise Handoff("form_changed")
    if not found[0].required or found[0].value or len(resume_fields(fields)) != 1:
        raise Handoff("form_changed")
    if len(page.retained(fields)) != len(page.written):
        raise Handoff("form_changed")
    if not page.fill(found[0], row["body"]):
        raise Handoff("form_changed")
    settle(page)
    fields = page.checked_fields(complete=True)
    if len(resume_fields(fields)) != 1 or len(page.retained(fields)) != len(page.written):
        raise Handoff("form_changed")
    missing = [item for item in fields if item.required and not item.value]
    page.review_fields = [item for item in missing if item in page.review_fields]
    invalid = [item for item in page.invalid_fields(fields) if item not in missing]
    if invalid or missing:
        reason = "invalid_fields" if invalid else "required_fields"
        return result("needs_input", reason, len(page.written), [question(item) for item in missing + invalid])
    if fields != page.checked_fields(complete=True):
        raise Handoff("form_changed")
    return result("ready_for_review", "form_filled", len(page.written))
