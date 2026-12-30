"""Skills mentioned in open picks and saved jobs."""

from datetime import date

from ...errors import HirejutsuError
from ...fit import OPTIONAL, REQUIRED, job_skills
from ...models import Job
from ...resume import load_profile, spellings
from ...store import Store
from ..routes import Request, route

TOP_SKILLS = 8
EXAMPLES = 3


def shortlist(store: Store, day: date) -> list[Job]:
    """Use a single open copy of each posting, preferring the fuller description."""
    picks = [match.job for match in store.picks(day)]
    jobs = {}
    for job in picks + store.find_jobs(statuses=["saved"]):
        if job.closed_at or job.status not in ("new", "saved"):
            continue
        key = job.posting_key
        if key not in jobs or len(job.description) > len(jobs[key].description):
            jobs[key] = job
    return list(jobs.values())


def gaps(jobs: list[Job], skills: list[str]) -> list[dict]:
    """Rank missing skills by required mentions, then by total mentions."""
    known = {spellings(skill)[0][0].casefold() for skill in skills}
    rows = {}
    for job in jobs:
        for skill, part in job_skills(job, []):
            if part == OPTIONAL or skill.casefold() in known:
                continue
            row = rows.setdefault(skill, {"skill": skill, "jobs": 0, "required": 0, "examples": []})
            row["jobs"] += 1
            row["required"] += part == REQUIRED
            if len(row["examples"]) < EXAMPLES:
                row["examples"].append({"id": job.id, "title": job.title, "company": job.company})
    return sorted(rows.values(), key=lambda row: (-row["required"], -row["jobs"], row["skill"].casefold()))[:TOP_SKILLS]


@route("GET", "/api/skill-gaps")
def skill_gaps(request: Request) -> dict:
    """Compare the local shortlist with the main resume and extra skills."""
    jobs = shortlist(request.app.store, date.today())
    if not jobs:
        return {"jobs": 0, "skills": []}
    try:
        profile = load_profile(request.app.config)
    except (HirejutsuError, OSError):
        return {"jobs": len(jobs), "skills": [], "problem": "Check your resume and profile before comparing skills."}
    return {"jobs": len(jobs), "skills": gaps(jobs, profile.skills)}
