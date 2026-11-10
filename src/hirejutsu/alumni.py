"""Looking for people at a company who went to your school or worked where you did. Off by default."""

from .applicant import Applicant
from .referrals import same_company


def backgrounds(applicant: Applicant) -> list[tuple[str, str]]:
    """Your schools and the companies you worked at before, as ("school", name) and ("work", name)."""
    # Like the Workday forms, a job without an end date is one you have now.
    current = [job.company for job in applicant.work if not job.end]
    found = [("school", school.school) for school in applicant.education]
    found += [("work", job.company) for job in applicant.work
              if job.end and not any(same_company(job.company, company) for company in current)]
    return list(dict.fromkeys(found))
