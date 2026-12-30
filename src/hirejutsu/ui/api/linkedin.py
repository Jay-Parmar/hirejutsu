"""Review exported LinkedIn emails and record sends made elsewhere."""

from pathlib import PureWindowsPath
from urllib.parse import urlsplit

from ... import outreach, outreach_batches
from ...applicant import EMAIL
from ...destinations import posting_for
from ...store import Store
from ..routes import ApiError, Request, route

CHANGED = "This export changed or is unavailable. Prepare fresh LinkedIn drafts."


def _source(value: str) -> str:
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname and url.username is None and "\\" not in url.netloc:
            return value
    except ValueError:
        pass
    return ""


def _matches(job, record: dict, excluded: set[str]) -> bool:
    return (job is not None and job.source == "linkedin" and job.closed_at is None
            and job.status in ("new", "saved") and job.key not in excluded and job.posting_key not in excluded
            and job.key == record["job_key"] and job.url == record["url"]
            and outreach_batches.posting_revision(job) == record.get("posting_revision")
            and record["confidence"] in ("stated", "site") and bool(EMAIL.fullmatch(record["email"])))


def _contacts(store: Store) -> tuple[dict, dict]:
    """Last contact by posting and by address, excluding unrelated note text."""
    postings, addresses = {}, {}
    for job_id, events in store.histories().items():
        job = None
        for _, at, note in events:
            if not note.startswith(outreach.EMAILED):
                continue
            job = job or store.get_job(job_id)
            if not job:
                continue
            sent = postings.setdefault(job.posting_key, {})
            for value in note[len(outreach.EMAILED):].split(","):
                address = value.strip().lower()
                if EMAIL.fullmatch(address):
                    day = at.astimezone().date().isoformat()
                    sent[address] = max(day, sent.get(address, ""))
                    addresses[address] = max(day, addresses.get(address, ""))
    return postings, addresses


def _review(record: dict, sent: dict, previous: str) -> dict:
    address = record["email"]
    text = record["body"]
    if record["resume_attached"]:
        text = text.replace(outreach.ATTACHED_REFERRAL, outreach.REFERRAL, 1)
    return {
        "id": record["eml_sha256"], "job_id": record["job_id"], "title": record["title"],
        "to": address, "name": record["name"], "subject": record["subject"], "text": record["body"],
        "copy_text": text,
        "filename": PureWindowsPath(record["eml"]).name,
        "source": _source(record["contact_source_url"]),
        "origin": "Job post" if record["confidence"] == "stated" else "Public recruiting page",
        "evidence": record["company_evidence"],
        "resume": PureWindowsPath(record["resume_path"]).name if record["resume_attached"] else "",
        "sent": sent.get(address, ""), "previous": previous,
        "others": [other for other in sent if other != address],
    }


@route("GET", "/api/outreach/linkedin")
def review(request: Request) -> dict:
    """Group a single local export by company."""
    config, store = request.app.config, request.app.store
    batches = outreach_batches.recent(config)
    batch = request.query.get("batch", batches[0] if batches else "")
    if batch and batch not in batches:
        raise ApiError("Choose a recent LinkedIn export.")
    records, problems = [], []
    if batch:
        try:
            records = outreach_batches.load(config, batch)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            problems.append(CHANGED)
    postings, addresses = _contacts(store) if records else ({}, {})
    excluded = store.outreach_exclusions() if records else set()
    groups, jobs = {}, {}
    remaining = 0
    for record in records:
        posting = posting_for(record["url"])
        sent = postings.get(posting[1] if posting else record["job_key"], {})
        if record["email"] not in sent:
            number = record["job_id"]
            if number not in jobs:
                jobs[number] = store.get_job(number)
            if not _matches(jobs[number], record, excluded):
                problems.append("Some jobs changed, closed or were already reviewed. Their unsent drafts are hidden.")
                continue
            if not outreach_batches.email_matches(config, batch, record):
                problems.append("Some email files changed or are unavailable. Prepare fresh LinkedIn drafts.")
                continue
        item = _review(record, sent, addresses.get(record["email"], ""))
        company = record["company"]
        group = groups.setdefault(company.casefold(), {"company": company, "drafts": []})
        group["drafts"].append(item)
        remaining += not item["sent"]
    return {
        "date": "LinkedIn outreach", "count": f"{remaining} to review", "problem": " ".join(dict.fromkeys(problems)),
        "batch": batch, "batches": batches, "companies": list(groups.values()),
    }


@route("POST", "/api/outreach/linkedin/sent")
def record_sent(request: Request) -> dict:
    """Record just the selected recipient, after rechecking the saved message."""
    if request.body.keys() != {"batch", "id", "confirmed"} or request.body.get("confirmed") is not True:
        raise ApiError("Confirm you already sent this message.")
    config, store = request.app.config, request.app.store
    batch, selected = request.text("batch"), request.text("id")
    try:
        records = outreach_batches.load(config, batch)
        record = next(item for item in records if item["eml_sha256"] == selected)
        if not outreach_batches.email_matches(config, batch, record):
            raise ApiError(CHANGED)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, StopIteration):
        raise ApiError(CHANGED) from None
    with store._write():
        job = store.get_job(record["job_id"])
        if not _matches(job, record, store.outreach_exclusions()):
            raise ApiError("The job changed, closed or was already reviewed. Check the posting.")
        postings, _ = _contacts(store)
        address = record["email"]
        if address in postings.get(job.posting_key, {}):
            raise ApiError("Already recorded for this recipient and job.")
        store.add_note(job.id, outreach.sent_note([address]))
    return {"id": job.id, "to": address}
