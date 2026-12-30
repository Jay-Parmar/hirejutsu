"""Local plan, coverage and review paths for optional boards."""

import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import yaml

from hirejutsu import board_application
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from test_agent_run import agent
from test_board_targets import BOARDS, PAGES, POSTINGS
from uiclient import AppClient


def configure(home, boards):
    settings = {"resume": "resume.pdf", "playbooks": boards}
    (home / "config.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")


@pytest.fixture
def board_home(tmp_path, monkeypatch):
    monkeypatch.setattr(board_application, "run", lambda *args: pytest.fail("unexpected browser"))
    configure(tmp_path, BOARDS)
    (tmp_path / "applicant.yaml").write_text(
        "first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n", encoding="utf-8"
    )
    shutil.copyfile(Path(__file__).parent / "fixtures" / "resume.pdf", tmp_path / "resume.pdf")
    with Store(tmp_path / "hirejutsu.db") as store:
        jobs = [
            Job("smartrecruiters", "234", "Engineer", "Acme", POSTINGS["smartrecruiters"] + "-engineer"),
            Job("workable", "AbC", "Engineer", "Acme", POSTINGS["workable"]),
            Job("recruitee", "38", "Engineer", "Acme", POSTINGS["recruitee"]),
            Job("workable", "bad", "Engineer", "Acme", POSTINGS["workable"].replace("AbC", "mismatch")),
        ]
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(i), 0.9) for i in range(1, 5)])
    return tmp_path


def test_agent_prepares_only_eligible_boards_and_counts_verified_outcomes(board_home, capsys, monkeypatch):
    home = board_home
    configure(home, {})
    assert agent(home, capsys, "coverage")["manual"] == 4
    assert agent(home, capsys, "prepare")["planned"] == 0
    assert agent(home, capsys, "job", "1")["manual"] == "smartrecruiters"
    configure(home, BOARDS)
    assert agent(home, capsys, "prepare")["planned"] == 3
    assert agent(home, capsys, "job", "4")["manual"] == "workable"

    def fill(settings, url, details, resume, letter, review):
        assert settings["playbooks"] == BOARDS
        assert url == PAGES[portal]
        assert resume.read_bytes() == (home / "resume.pdf").read_bytes() and resume.parent != home
        review({"status": "ready_for_review", "reason": "form_filled"})

    monkeypatch.setattr(board_application, "run", fill)
    for i, portal in enumerate(BOARDS, start=1):
        job = agent(home, capsys, "job", str(i))
        assert job["portal"] == portal and "manual" not in job
        outcome = agent(home, capsys, "fill", str(i))
        assert outcome == {"job_id": i, "status": "ready_for_review", "reason": "form_filled"}
    counts = agent(home, capsys, "coverage")
    assert counts["supported"] == 3 and counts["manual"] == 1
    assert counts["outcomes"] == {key: {"ready_for_review": 1} for key in BOARDS}
    with Store(home / "hirejutsu.db") as store:
        assert all(store.get_job(i).status == "new" for i in range(1, 5))


def test_desktop_offers_only_enabled_boards_and_revocation_blocks_old_plan(board_home, capsys):
    home = board_home
    configure(home, {"workable": ["acme"]})
    with AppClient(home) as client:
        manual = client.get("/api/jobs/1")
        assert manual["manual_portal"] == "SmartRecruiters" and not manual["can_prepare"]
        enabled = client.get("/api/jobs/2")
        assert enabled["form"] == "Workable" and enabled["can_prepare"]
        assert not enabled["manual_portal"] and not enabled["can_assist"]
        assert client.get("/api/jobs/4")["manual_portal"] == "Workable"
        assert client.post("/api/applications/prepare") == {"prepared": 1, "issues": 0}
        card, = client.get("/api/applications?stage=fill")["items"]
        assert card["portal"] == "workable" and card["destination"] == PAGES["workable"]
        configure(home, {})
        changed, = client.get("/api/applications?stage=changed")["items"]
        assert changed["changed"] == ["destination"] and not changed["destination"]
    assert agent(home, capsys, "fill", "2", code=1)["reason"] == "unsupported_portal"


def test_direct_fill_routes_a_supported_link_and_keeps_the_saved_decision(board_home, capsys, monkeypatch):
    opened = []

    def fill(settings, url, details, resume, letter, review):
        assert settings["playbooks"] == BOARDS
        opened.append(url)
        review({"status": "ready_for_review", "reason": "form_filled"})

    monkeypatch.setattr(board_application, "run", fill)
    cmd = ["--home", str(board_home), "fill"]
    assert main([*cmd, PAGES["workable"] + "?utm_source=feed"]) == 0
    assert "Workable" in capsys.readouterr().out
    with Store(board_home / "hirejutsu.db") as store:
        store.set_status(2, "applied")
    assert main([*cmd, POSTINGS["workable"]]) == 2
    assert "job already reviewed" in capsys.readouterr().out
    assert main([*cmd, POSTINGS["workable"].replace("AbC", "mismatch"), "--resume", "resume.pdf"]) == 2
    assert "plan changed" in capsys.readouterr().out
    assert opened == [PAGES["workable"]]


def test_split_name_required_before_preparing_a_named_board(board_home, capsys):
    (board_home / "applicant.yaml").write_text("first_name: Asha\nemail: asha@example.com\n", encoding="utf-8")
    result = agent(board_home, capsys, "prepare", code=1)
    assert result["issues"] == {"applicant_needs_name_and_email": 2}
    assert result["planned"] == 1
