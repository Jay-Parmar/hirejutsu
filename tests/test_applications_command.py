"""The application CLI against saved jobs and an isolated applicant profile."""

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from sqlite3 import OperationalError

import pytest

from hirejutsu import applications, tailor
from hirejutsu.applicant import load_applicant
from hirejutsu.bank import Bank
from hirejutsu.cli import main
from hirejutsu.config import load_config
from hirejutsu.models import Job, Match
from hirejutsu.resume import read_text
from hirejutsu.store import Store


@pytest.fixture
def home(tmp_path):
    (tmp_path / "config.yaml").write_text("resume: resume.pdf\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text(
        "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n", encoding="utf-8"
    )
    shutil.copyfile(Path(__file__).parent / "fixtures" / "resume.pdf", tmp_path / "resume.pdf")
    jobs = [
        Job("lever", "backend", "Backend Engineer", "Acme", "https://jobs.lever.co/acme/backend"),
        Job("lever", "frontend", "Frontend Engineer", "Acme", "https://jobs.lever.co/acme/frontend"),
        Job("ashby", "data", "Data Engineer", "Acme", "https://jobs.ashbyhq.com/acme/data"),
    ]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
    return tmp_path


def run(home, capsys, *args):
    code = main(["--home", str(home), "applications", *args])
    return code, json.loads(capsys.readouterr().out)


def test_saved_lever_jobs_use_exact_documents_and_keep_results_on_prepare(home, capsys, monkeypatch):
    config = load_config(home)
    with Store(config.db_path) as store:
        for job_id in (1, 2):
            job = store.get_job(job_id)
            resume = tailor.resume_for(job, Bank(), load_applicant(config), 100)
            tailor.save(resume, f"For {job.title}", config, date(2026, 12, 29))

    def sandbox(settings, url, details, resume, letter, handoff):
        job_id, title = (1, "Backend Engineer") if url.endswith("/backend/apply") else (2, "Frontend Engineer")
        assert url == f"https://jobs.lever.co/acme/{'backend' if job_id == 1 else 'frontend'}/apply"
        assert details.email == "asha@example.com"
        assert read_text(letter).strip() == f"For {title}"
        with Store(config.db_path) as store:
            record = store.application(job_id)
            assert record["running"]
            assert resume.read_bytes() == Path(record["plan"]["resume"]["path"]).read_bytes()
            assert resume != Path(record["plan"]["resume"]["path"])
            handoff({"status": "ready_for_review", "reason": "review", "filled": 4, "questions": []})
            assert store.application(job_id)["result"]["status"] == "ready_for_review"

    monkeypatch.setattr(applications.lever_application, "run", sandbox)
    for job in ("1", "2"):
        assert run(home, capsys, "prepare", job)[1]["status"] == "prepared"
        code, filled = run(home, capsys, "fill", job)
        assert code == 0 and filled["status"] == "ready_for_review"
        assert run(home, capsys, "prepare", job)[1]["status"] == "ready_for_review"
        assert not run(home, capsys, "status", job)[1]["running"]
    assert run(home, capsys, "status")[1]["counts"] == {"ready_for_review": 2}
    with Store(config.db_path) as store:
        assert store.get_job(1).status == store.get_job(2).status == "new"
        assert store.history(1) == store.history(2) == []


def test_updated_profile_needs_a_fresh_plan_before_opening_browser(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == 0
    (home / "applicant.yaml").write_text("first_name: Alex\nemail: alex@example.com\n", encoding="utf-8")
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("opened browser"))
    assert run(home, capsys, "fill", "1") == (1, {"job_id": 1, "status": "blocked", "reason": "plan_changed"})
    assert run(home, capsys, "status", "1")[1]["reason"] == "plan_changed"
    assert run(home, capsys, "status")[1]["prepared"] == []
    assert run(home, capsys, "prepare", "1")[0] == 0


def test_mixed_applicant_keys_return_a_json_error(home, capsys):
    with (home / "applicant.yaml").open("a", encoding="utf-8") as profile:
        profile.write('answers: {expected_salary: "100000", 123: "answer"}\n')
    assert run(home, capsys, "prepare", "1") == (
        1, {"job_id": 1, "status": "blocked", "reason": "invalid_applicant_profile"},
    )


def test_staged_file_refuses_bytes_that_changed_after_preparation(home):
    resume = home / "resume.pdf"
    planned = applications.attachment(resume)
    resume.write_bytes(b"changed")
    with pytest.raises(applications.ApplicationBlocked, match="plan_changed"):
        applications.stage_file(home / "stage", planned)
    assert not (home / "stage").exists()


def test_next_runner_recovers_abandoned_work_and_keeps_open_slot_exclusive(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == run(home, capsys, "prepare", "2")[0] == 0
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])

    with applications.runner_lock(home):
        assert run(home, capsys, "fill", "2")[1]["reason"] == "runner_busy"
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: args[-1]({
        "status": "needs_user", "reason": "form_unavailable", "filled": 0, "questions": [],
    }))
    assert run(home, capsys, "fill", "2")[1]["status"] == "needs_user"
    assert run(home, capsys, "status", "1")[1]["reason"] == "interrupted"
    assert len(run(home, capsys, "status")[1]["attention"]) == 2


def test_unsupported_and_already_applied_jobs_are_skipped_without_a_browser(home, capsys, monkeypatch):
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("opened browser"))
    assert run(home, capsys, "prepare", "3")[1]["reason"] == "unsupported_portal"
    assert run(home, capsys, "prepare", "1")[0] == 0
    with Store(home / "hirejutsu.db") as store:
        store.set_status(1, "applied")
    assert run(home, capsys, "fill", "1")[1]["reason"] == "job_already_reviewed"
    assert run(home, capsys, "status")[1]["prepared"] == []


def test_browser_block_returns_nonzero_and_persists_the_report(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == 0
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: args[-1]({
        "status": "blocked", "reason": "browser_unavailable", "filled": 0, "questions": [],
    }))
    code, result = run(home, capsys, "fill", "1")
    assert code == 1 and result["reason"] == "browser_unavailable"
    assert run(home, capsys, "status", "1")[1]["reason"] == "browser_unavailable"


def test_cleanup_failure_emits_one_result_then_reports_the_error_on_stderr(home, capsys, monkeypatch):
    assert run(home, capsys, "prepare", "1")[0] == 0
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: args[-1]({
        "status": "ready_for_review", "reason": "form_filled", "filled": 3, "questions": [],
    }))

    def busy(store, job_id):
        raise OperationalError("database is locked")

    monkeypatch.setattr(Store, "release_application", busy)
    assert main(["--home", str(home), "applications", "fill", "1"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "ready_for_review"
    assert "storage_unavailable" in captured.err


def test_prepare_today_reports_only_open_unreviewed_picks(home, capsys, monkeypatch):
    monkeypatch.setattr(applications.lever_application, "run", lambda *args: pytest.fail("opened browser"))
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "skipped")
        store.record_picks(datetime.now().astimezone().date(), [
            Match(store.get_job(job_id), 0.9) for job_id in (1, 2, 3)
        ])
    code, status = run(home, capsys, "prepare", "--today")
    assert code == 0
    assert status == {
        "counts": {"blocked": 1, "prepared": 1}, "running": None, "prepared": [1],
        "attention": [{"job_id": 3, "status": "blocked", "reason": "unsupported_portal"}],
    }
    assert run(home, capsys, "prepare", "--today")[1] == status


def test_hosted_greenhouse_uses_the_same_plan_and_review_flow(home, capsys, monkeypatch):
    job = Job("greenhouse", "12345", "Data Engineer", "Acme", "https://boards.greenhouse.io/acme/jobs/12345")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))

    def review(settings, url, details, resume, letter, handoff):
        assert url == "https://job-boards.greenhouse.io/acme/jobs/12345"
        assert details.name == "Asha Rao"
        assert resume.name == "resume.pdf"
        handoff({"status": "ready_for_review", "reason": "form_filled", "filled": 4, "questions": []})

    monkeypatch.setattr(applications.greenhouse_application, "run", review)
    assert run(home, capsys, "prepare", "4")[1]["portal"] == "greenhouse"
    assert run(home, capsys, "fill", "4")[1]["status"] == "ready_for_review"
    assert run(home, capsys, "status", "4")[1]["status"] == "ready_for_review"


def test_ashby_prepares_a_full_name_and_returns_only_the_unanswered_fields(home, capsys, monkeypatch):
    (home / "applicant.yaml").write_text("first_name: Asha\nemail: asha@example.com\n", encoding="utf-8")
    posting = "14e40315-7f38-4723-b87b-54b104ccb147"
    url = f"https://jobs.ashbyhq.com/acme/{posting}"
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("ashby", posting, "Accountant", "Acme", url + "?source=board"),
            Job("greenhouse", "456", "Accountant", "Other", "https://boards.greenhouse.io/other/jobs/456"),
        ], datetime.now(timezone.utc))

    questions = [{"id": "reason", "kind": "textarea", "label": "Why Acme?"}]

    def fill(settings, destination, details, resume, letter, handoff):
        assert destination == url + "/application"
        assert details.name == "Asha"
        assert resume.name == "resume.pdf"
        handoff({"status": "needs_input", "reason": "required_fields", "filled": 3, "questions": questions})

    monkeypatch.setattr(applications.ashby_application, "run", fill)
    assert run(home, capsys, "prepare", "4")[1]["portal"] == "ashby"
    assert run(home, capsys, "prepare", "5")[1]["reason"] == "applicant_needs_name_and_email"
    code, result = run(home, capsys, "fill", "4")
    assert code == 0
    assert result == {"job_id": 4, "status": "needs_input", "reason": "required_fields",
                      "filled": 3, "questions": questions}
    assert run(home, capsys, "status", "4")[1]["questions"] == questions
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(4).status == "new"


def test_questions_only_shows_open_jobs_and_excludes_saved_answers(home, capsys):
    assert run(home, capsys, "questions") == (0, {"items": [], "next_after": None})
    question = {"id": "motivation", "kind": "textarea", "label": "Why Acme?"}
    result = {"status": "needs_input", "questions": [{**question, "value": "private"}]}
    for job_id in (1, 2):
        assert run(home, capsys, "prepare", str(job_id))[0] == 0
    with Store(home / "hirejutsu.db") as store:
        store.set_status(2, "saved")
        for job_id in (1, 2):
            assert store.claim_application(job_id, store.application(job_id)["plan"])
            store.finish_application(job_id, result)
            if job_id == 1:
                store.release_application(job_id)
        store.set_status(1, "applied")
        assert run(home, capsys, "questions") == (0, {
            "items": [{"job_id": 2, "title": "Frontend Engineer", "company": "Acme", "questions": [question]}],
            "next_after": None,
        })
        assert store.application(2)["running"]
        assert store.recover_applications() == 1
        assert run(home, capsys, "questions")[1]["items"][0]["questions"] == [question]
        store.record_listings("lever", {"Acme": set()}, datetime.now(timezone.utc))
    assert run(home, capsys, "questions") == (0, {"items": [], "next_after": None})


def test_questions_can_page_through_jobs_without_repeating_them(home, capsys):
    jobs = [Job("lever", str(n), "Developer", "Acme", f"https://jobs.lever.co/acme/{n}") for n in range(11)]
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        for job_id in range(4, 15):
            plan = {"url": store.get_job(job_id).url}
            store.prepare_application(job_id, plan)
            assert store.claim_application(job_id, plan)
            store.finish_application(job_id, {"status": "needs_input", "questions": [{"label": "Why us?"}]})
            store.release_application(job_id)
    _, first = run(home, capsys, "questions")
    assert [item["job_id"] for item in first["items"]] == list(range(4, 14))
    assert first["next_after"] == 13
    _, second = run(home, capsys, "questions", "--after", str(first["next_after"]))
    assert [item["job_id"] for item in second["items"]] == [14]
    assert second["next_after"] is None


def test_status_pages_only_active_ids_in_the_requested_stage(home, capsys):
    jobs = [Job("lever", str(n), "Developer", "Acme", f"https://jobs.lever.co/acme/{n}") for n in range(12)]
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        for job_id in range(1, 16):
            plan = {"url": store.get_job(job_id).url}
            store.prepare_application(job_id, plan)
            if job_id != 5:
                assert store.claim_application(job_id, plan)
                store.finish_application(job_id, {"status": "ready_for_review"})
                store.release_application(job_id)
        store.set_status(1, "applied")
        store.set_status(2, "saved")
        store.set_status(3, "skipped")
        store.record_listings("lever", {"Acme": {store.get_job(i).key for i in range(1, 15)}},
                              datetime.now(timezone.utc))
    args = ("status", "--stage", "ready_for_review")
    assert run(home, capsys, *args) == (0, {"job_ids": [2, 4, *range(6, 14)], "next_after": 13})
    assert run(home, capsys, *args, "--after", "13") == (0, {"job_ids": [14], "next_after": None})
    assert run(home, capsys, *args, "--after", "14") == (0, {"job_ids": [], "next_after": None})
    assert run(home, capsys, "status", "--stage", "prepared")[1]["job_ids"] == [5]


def test_status_stage_includes_the_running_application_until_release(home, capsys):
    run(home, capsys, "prepare", "1")
    with Store(home / "hirejutsu.db") as store:
        assert store.claim_application(1, store.application(1)["plan"])
        assert run(home, capsys, "status", "--stage", "filling")[1]["job_ids"] == [1]
        store.finish_application(1, {"status": "needs_user", "reason": "form_unavailable"})
        store.set_status(1, "applied")
        assert run(home, capsys, "status", "--stage", "needs_user")[1]["job_ids"] == [1]
        store.release_application(1)
    assert run(home, capsys, "status", "--stage", "needs_user")[1]["job_ids"] == []


def test_status_requires_a_stage_to_continue_after_an_id(home, capsys):
    assert run(home, capsys, "status", "--after", "4") == (
        1, {"job_id": None, "status": "blocked", "reason": "stage_required"},
    )


@pytest.mark.parametrize("args", [
    ("prepare", "0"), ("fill", str(2**63)), ("status", str(2**63)), ("status", "abc"),
    ("status", "--stage", "prepared", "--after", str(2**63)),
    ("questions", "--after", str(2**63)), ("questions", "--after", "-1"),
])
def test_invalid_application_ids_are_usage_errors(tmp_path, capsys, args):
    with pytest.raises(SystemExit) as error:
        main(["--home", str(tmp_path), "applications", *args])
    assert error.value.code == 2
    assert "job ID" in capsys.readouterr().err


def test_application_cursor_bounds(home, capsys):
    assert run(home, capsys, "prepare", "1")[0] == 0
    args = ("status", "--stage", "prepared", "--after")
    assert run(home, capsys, *args, "0")[1]["job_ids"] == [1]
    assert run(home, capsys, *args, str(2**63 - 1))[1] == {"job_ids": [], "next_after": None}
