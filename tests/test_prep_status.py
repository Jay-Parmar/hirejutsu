from datetime import datetime, timezone

import pytest

from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://boards.greenhouse.io/acme/jobs/1",
           description="Requirements:\n- Python")


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Asha Rao\n- Built payment APIs in Python\n", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\ncompanies:\n  builtin: false\n", encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME], datetime.now(timezone.utc))
    return tmp_path


def hj(home, *args):
    return main(["--home", str(home), *args])


def pack(home):
    return home / "reports" / f"prep-Acme-{datetime.now().astimezone().date().isoformat()}.md"


def status(home):
    with Store(home / "hirejutsu.db") as store:
        return store.get_job(1).status


def test_an_interview_gets_its_prep_pack(home, capsys):
    assert hj(home, "status", "1", "interview", "--note", "call on Tuesday") == 0
    out = capsys.readouterr().out
    assert "Marked job 1 as interview: Backend Engineer at Acme\n" in out
    assert f"Saved {pack(home)}\n" in out
    assert f"Saved {pack(home).with_suffix('.html')}\n" in out
    assert " interview: call on Tuesday\n" in pack(home).read_text(encoding="utf-8")


def test_an_interview_for_todays_pick_gets_its_pack_too(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(1), 0.5)])
    assert hj(home, "status", "-t", "1", "interview") == 0
    assert pack(home).exists()


@pytest.mark.parametrize("args", [["status", "1", "offer"], ["status", "1", "rejected"], ["applied", "1"],
                                  ["save", "1"], ["skip", "1"]])
def test_other_statuses_get_no_pack(home, args):
    assert hj(home, *args) == 0
    assert not (home / "reports").exists()


def test_prep_auto_false_leaves_the_pack_to_the_prep_command(home, capsys):
    (home / "config.yaml").write_text("resume: resume.txt\nprep:\n  auto: false\n", encoding="utf-8")
    assert hj(home, "status", "1", "interview") == 0
    assert "Saved" not in capsys.readouterr().out
    assert not (home / "reports").exists()
    assert status(home) == "interview"
    assert hj(home, "prep", "1") == 0
    assert pack(home).exists()


def test_the_interview_is_marked_even_when_the_pack_cannot_be_written(home, capsys):
    (home / "resume.txt").unlink()
    assert hj(home, "status", "1", "interview") == 0
    assert "No prep pack for job 1: Resume not found at" in capsys.readouterr().out
    assert status(home) == "interview"


def test_a_pack_that_cannot_be_saved_is_reported_too(home, capsys):
    (home / "reports").write_text("a file where the folder should be", encoding="utf-8")
    assert hj(home, "status", "1", "interview") == 0
    assert "No prep pack for job 1: " in capsys.readouterr().out
    assert status(home) == "interview"
