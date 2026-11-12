from datetime import date

from hirejutsu.models import Job, Match
from hirejutsu.report import markdown

DAY = date(2026, 11, 12)
PICK = Match(Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1", id=12), 0.5)
TODO = ["Apply to 1 pick: #1", "Follow up on 1 job: Data Engineer at Globex", "Run hirejutsu followups for the full list."]


def test_the_report_starts_with_the_today_part():
    assert markdown([PICK], DAY, TODO).startswith(
        "# Job picks for 2026-11-12\n\n"
        "## Today\n\n"
        "- Apply to 1 pick: #1\n"
        "- Follow up on 1 job: Data Engineer at Globex\n"
        "- Run hirejutsu followups for the full list.\n\n"
        "## 1. Backend Engineer at Acme\n"
    )


def test_the_report_has_no_today_part_with_nothing_to_do():
    assert markdown([PICK], DAY, []) == markdown([PICK], DAY)
    assert "## Today" not in markdown([PICK], DAY)
