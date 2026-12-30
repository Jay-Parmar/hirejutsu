"""Skill gaps across unique open picks and saved postings."""

from datetime import date, datetime, timedelta, timezone

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api.skill_gaps import EXAMPLES, TOP_SKILLS, gaps
from uiclient import AppClient

NOW = datetime.now(timezone.utc)


def job(number, description="", *, source="lever", link=None):
    return Job(source, str(number), "Engineer", f"Co {number}", link or f"https://jobs.lever.co/x/{number}",
               id=number, description=description)


def test_missing_resume_and_empty_shortlist_do_not_claim_gaps(tmp_path):
    with AppClient(tmp_path) as client, Store(tmp_path / "hirejutsu.db") as store:
        assert client.get("/api/skill-gaps") == {"jobs": 0, "skills": []}
        store.upsert_jobs([job(1, "Kubernetes")], NOW)
        store.set_status(1, "saved")
        result = client.get("/api/skill-gaps")
        assert result["jobs"] == 1 and result["skills"] == []
        assert "resume" in result["problem"] and str(tmp_path) not in result["problem"]


def test_unique_open_jobs_and_skill_aliases_with_required_skills_first(tmp_path):
    (tmp_path / "resume.txt").write_text("JS, Python and private details", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\nprofile:\n  skills: [AWS]\n", encoding="utf-8")
    with AppClient(tmp_path) as client, Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            job(1, "Docker\nRequired:\nJavaScript, Kubernetes, K8s and Amazon Web Services\nBonus:\nTerraform"),
            job(2, "Docker, Python and private recruiter text"),
            job(3, "Docker, Kubernetes"),
            job(4, "Rust", source="board", link="https://jobs.lever.co/x/1/apply"),
            job(5, "Ruby"), job(6, "Ruby"), job(7, "Ruby"), job(8, "Ruby"), job(9, "Ruby"),
        ], NOW)
        store.record_picks(date.today(), [Match(store.get_job(i), 0.8) for i in (1, 2, 5, 6)])
        store.record_picks(date.today() - timedelta(days=1), [Match(store.get_job(7), 0.8)])
        for number in (2, 3, 4, 8):
            store.set_status(number, "saved")
        store.record_listings("lever", {"Co 8": set()}, NOW)
        store.set_status(5, "skipped")
        store.set_status(6, "applied")
        store.add_note(2, "private note")
        result = client.get("/api/skill-gaps")
        assert result["jobs"] == 3
        assert [(item["skill"], item["jobs"], item["required"]) for item in result["skills"]] == [
            ("Kubernetes", 2, 1), ("Docker", 3, 0),
        ]
        assert result["skills"][0]["examples"][0] == {"id": 1, "title": "Engineer", "company": "Co 1"}
        assert "private" not in str(result)


def test_results_and_examples_are_bounded():
    text = "JavaScript JS K8s Kubernetes Go Docker C++ Terraform Rust Python SQL C#"
    rows = gaps([job(n, text) for n in range(10)], [])
    assert len(rows) == TOP_SKILLS
    assert all(row["jobs"] == 10 and len(row["examples"]) == EXAMPLES for row in rows)
