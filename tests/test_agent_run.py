"""One local pass over the daily picks and application queue."""

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from hirejutsu import agent_run, ai, applications
from hirejutsu.cli import main
from hirejutsu.commands import fetch
from hirejutsu.models import Job, Match
from hirejutsu.pipeline import FetchResult
from hirejutsu.store import Store
from test_applications_command import home


def agent(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", *args]) == code
    captured = capsys.readouterr()
    assert not captured.err
    assert len(captured.out.splitlines()) == 1
    return json.loads(captured.out)


@pytest.mark.parametrize("margin", ["", "1"])
def test_local_run_picks_and_prepares_without_ai_or_reports(home, capsys, monkeypatch, margin):
    config = ("resume: resume.pdf\nprofile:\n  titles: [Backend Engineer]\n"
              f"ai:\n  enabled: true\n  borderline_margin: {margin}\nranking:\n  top: 1\n")
    (home / "config.yaml").write_text(config, encoding="utf-8")
    monkeypatch.setattr(ai, "rerank", lambda *args: pytest.fail("model call"))
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: pytest.fail("unexpected fetch"))
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("browser opened"))
    result = agent(home, capsys, "run", "--prepare")
    assert result["added"] == result["planned"] == 1
    assert "fetch" not in result and "issues" not in result
    assert "resume.pdf" not in str(result)
    with Store(home / "hirejutsu.db") as store:
        assert [match.job.id for match in store.picks(date.today())] == [1]
        assert store.application(1)["result"] == {"status": "prepared"}
    assert (home / "config.yaml").read_text(encoding="utf-8") == config
    assert not (home / "reports").exists()
    assert not (home / "companies.yaml").exists()


def test_bulk_preparation_keeps_previous_answers_even_if_the_plan_would_change(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(i), 0.9) for i in (1, 2, 3)])
        store.set_status(2, "saved")
    result = agent(home, capsys, "prepare")
    assert result["planned"] == 2 and "issues" not in result
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])
        answer = {"status": "needs_input", "questions": [{"id": "why", "label": "Why Acme?"}]}
        store.finish_application(1, answer)
        store.release_application(1)
        store.set_status(2, "applied")
    (home / "applicant.yaml").write_text("first_name: Kim\nemail: kim@example.com\n", encoding="utf-8")
    result = agent(home, capsys, "run", "--prepare")
    assert result["kept"] == 1 and result["planned"] == 0
    with Store(home / "hirejutsu.db") as store:
        assert store.application(1)["result"] == answer
    assert agent(home, capsys, "prepare", "1", "1")["planned"] == 1
    with Store(home / "hirejutsu.db") as store:
        assert store.application(1)["result"] == {"status": "prepared"}


def test_prepare_skips_closed_and_reviewed_picks_and_reports_explicit_failures(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(i), 0.9) for i in (1, 2, 3)])
        store.set_status(2, "applied")
        store.record_listings("lever", {"Acme": {"lever:frontend"}}, datetime.now(timezone.utc))
    assert agent(home, capsys, "prepare")["planned"] == 0
    result = agent(home, capsys, "prepare", "1", "2", "3", *map(str, range(4, 104)), code=1)
    assert result["planned"] == 0
    assert result["issues"] == {"posting_closed": 1, "job_already_reviewed": 1, "unsupported_portal": 1,
                                "unknown_job": 100}
    assert result["issue_ids"] == [1, 2, 3, 4, 5]


def test_mixed_prepare_reports_partial_failure_and_repeating_an_id_keeps_its_plan(home, capsys):
    result = agent(home, capsys, "prepare", "1", "404", "1", code=1)
    assert result["planned"] == 1 and result["issues"] == {"unknown_job": 1}
    assert result["issue_ids"] == [404] and result["inbox"]["prepared"] == [1]
    repeated = agent(home, capsys, "prepare", "1")
    assert repeated["planned"] == 0 and repeated["kept"] == 1


def test_fetch_summarizes_partial_failure_and_keeps_error_details_private(home, capsys, monkeypatch):
    def broken():
        raise ValueError("private")

    job = Job("lever", "python", "Python Engineer", "Other", "https://jobs.lever.co/other/python", description="python")
    sources = [SimpleNamespace(name="lever", fetch=lambda: [job], warning="secret"),
               SimpleNamespace(name="other", fetch=broken, warning="")]
    monkeypatch.setattr(fetch, "load_sources", lambda *args: sources)
    result = agent(home, capsys, "run", "--fetch", "--prepare")
    assert result["fetch"] == {"new": 1, "failed": 1, "warnings": 1}
    assert "secret" not in str(result) and "private" not in str(result)
    with Store(home / "hirejutsu.db") as store:
        assert store.application(4)["result"] == {"status": "prepared"}


@pytest.mark.parametrize("sources, expected", [
    ([], "no_sources"),
    ([FetchResult("lever", error="private")], "fetch_failed"),
])
def test_failed_fetch_does_not_pick_old_jobs(home, capsys, monkeypatch, sources, expected):
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: sources)
    assert agent(home, capsys, "run", "--fetch", code=1)["error"] == expected
    with Store(home / "hirejutsu.db") as store:
        assert store.picks(date.today()) == []


def test_missing_resume_stops_before_fetch(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: pytest.fail("unexpected fetch"))
    assert agent(tmp_path, capsys, "run", "--fetch", code=1)["error"] == "resume_unavailable"


def test_invalid_profile_config_is_distinct_from_a_missing_resume(tmp_path, capsys):
    (tmp_path / "config.yaml").write_text("profile: invalid\n", encoding="utf-8")
    assert agent(tmp_path, capsys, "run", code=1)["error"] == "invalid_config"


def test_successful_preparation_survives_an_unrelated_inbox_error(home, capsys):
    (home / "config.yaml").write_text("resume: resume.pdf\nfollowups: private\n", encoding="utf-8")
    result = agent(home, capsys, "prepare", "1", code=1)
    assert result == {"planned": 1, "inbox": {"error": "invalid_config"}}
    with Store(home / "hirejutsu.db") as store:
        assert store.application(1)["result"]["status"] == "prepared"


def test_repeated_runs_return_only_changes_and_keep_failures_visible(home, capsys):
    agent(home, capsys, "prepare", "1")
    first = agent(home, capsys, "run", "--prepare")
    assert 1 in first["inbox"]["prepared"]
    rev = first["inbox"]["rev"]
    assert agent(home, capsys, "--since", rev, "run", "--prepare") == {}
    assert agent(home, capsys, "--since", rev, "prepare") == {}
    failed = agent(home, capsys, "--since", rev, "prepare", "999", code=1)
    assert failed["issues"] == {"unknown_job": 1}
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
    changed = agent(home, capsys, "--since", rev, "run")
    assert changed["inbox"]["rev"] != rev


def test_repeat_poll_still_reports_fetch_warnings(home, capsys, monkeypatch):
    rev = agent(home, capsys, "run")["inbox"]["rev"]
    monkeypatch.setattr(agent_run, "fetch_jobs", lambda app: [FetchResult("lever", warning="slow")])
    result = agent(home, capsys, "--since", rev, "run", "--fetch")
    assert result["fetch"] == {"new": 0, "warnings": 1}
    assert result["inbox"] == {}


def test_ten_job_run_stays_small_even_with_long_descriptions(tmp_path, capsys):
    shutil.copyfile(Path(__file__).parent / "fixtures" / "resume.pdf", tmp_path / "resume.pdf")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.org\n",
                                             encoding="utf-8")
    (tmp_path / "config.yaml").write_text("profile:\n  titles: [Backend Engineer]\n", encoding="utf-8")
    jobs = [Job("lever", str(i), "Backend Engineer", f"Company {i}", f"https://jobs.lever.co/acme/{i}",
                remote=True, description="Build Python and Django services. " * 100) for i in range(10)]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
    args = ["--home", str(tmp_path), "agent"]
    assert main([*args, "run", "--prepare"]) == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result["planned"] == result["added"] == 10
    assert len(output.out.encode()) < 160 and not output.err
    assert main([*args, "--since", result["inbox"]["rev"], "run", "--prepare"]) == 0
    assert capsys.readouterr() == ("{}\n", "")
