"""Reuse recent LinkedIn job details when a search returns only a summary."""

import hashlib
import json
from dataclasses import replace

from .models import Job


def revision(job: Job) -> str:
    posted = job.posted_at.date().isoformat() if job.posted_at else None
    listing = [job.key, job.url, job.company, job.title, job.location, posted]
    return hashlib.sha256(json.dumps(listing).encode()).hexdigest()


def with_details(job: Job, saved: Job | None) -> Job:
    if job.description.strip():
        return replace(job, detail_revision=revision(job)) if job.id is None else job
    if not saved or not saved.description.strip() or revision(job) != revision(saved):
        return job
    if job.salary_min is None and job.salary_max is None:
        job = replace(job, salary_min=saved.salary_min, salary_max=saved.salary_max,
                      salary_currency=saved.salary_currency, salary_period=saved.salary_period)
    return replace(job, description=saved.description, detail_revision=saved.detail_revision,
                   remote=saved.remote if job.remote is None else job.remote)
