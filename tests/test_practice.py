"""Practice questions and evidence in saved interview packs."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from hirejutsu.fit import Fit
from hirejutsu.interviews import schedule
from hirejutsu.models import Job
from hirejutsu.practice import prepare
from hirejutsu.store import Store
from test_prep_command import home, prep, saved


def test_saved_rounds_have_distinct_prompts_in_both_formats(home):
    when = datetime.now(timezone.utc) + timedelta(days=4)
    with Store(home / "hirejutsu.db") as store:
        schedule(store, 1, "Coding <task>", when)
        schedule(store, 1, "Hiring manager", when + timedelta(hours=1))
    assert prep(home, "1") == 0
    text, html = saved(home), saved(home, "html")
    assert "### Coding <task>" in text
    assert "<h3>Coding &lt;task&gt;" in html and "<task>" not in html
    for page in (text, html):
        assert f"{when.astimezone():%Y-%m-%d %H:%M %z}" in page
        assert page.index("without charging twice") < page.index("Hiring manager ·") < page.index("disagreement")
        assert "Python · Built payment APIs in Python on AWS" in page
        assert "What have you tried with Kubernetes" in page
        assert "learn" in page


def test_no_round_or_resume_keeps_general_practice_grounded_in_the_job():
    job = Job("test", "1", "Analyst", "Acme", "https://example.org", description="Required skills\nSQL")
    practice = prepare(job, [], None, "unavailable")
    assert not practice.gaps and not practice.examples
    assert practice.source.startswith("Resume unavailable")
    assert practice.sessions[0].heading == "Role practice"
    assert "Analyst" in practice.sessions[0].questions[0]
    assert "SQL" in practice.sessions[0].questions[1]


def test_examples_are_limited_to_distinct_resume_lines_and_required_gaps():
    job = Job("test", "1", "Backend Engineer", "Acme", "https://example.org")
    fit = Fit(Path("resume.txt"), shown=[("Go", "Go and SQL services"), ("SQL", "Go and SQL services")],
              missing=[("Kubernetes", "required"), ("Rust", "nice to have")])
    session = {"round": "System design", "starts_at": "2027-08-10T09:00:00+05:30"}
    practice = prepare(job, [session], fit, "submitted")
    assert practice.examples == [("Go", "Go and SQL services")]
    assert practice.gaps == ["Kubernetes"]
    assert "confirmed resume" in practice.source
    assert "data flow" in practice.sessions[0].questions[0]
