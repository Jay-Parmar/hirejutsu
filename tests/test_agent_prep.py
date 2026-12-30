"""Read only the next practice session and optional examples."""

import json
from datetime import datetime, timedelta, timezone

from hirejutsu.cli import main
from hirejutsu.interviews import schedule
from hirejutsu.store import Store
from test_prep_command import home


def test_practice_reads_one_round_without_writing_or_repeating_private_context(home, capsys):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    with Store(home / "hirejutsu.db") as store:
        schedule(store, 1, "Phone screen", start, "Private meeting notes")
        schedule(store, 1, "Later round", start + timedelta(days=1))
        events = store.history(1)
    args = ["--home", str(home), "agent", "prep", "1"]
    assert main(args) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert len(output.splitlines()) == 1
    assert data["round"] == "Phone screen"
    assert datetime.fromisoformat(data["starts_at"]) == start
    assert data["basis"] == "current"
    assert data["shown"][0] == "Python"
    assert "Kubernetes" in data["gaps"]
    assert "one-minute" in data["questions"][0]
    for value in ["Private meeting notes", "Later round", "Priya", "jobs@acme", "Built payment APIs", str(home)]:
        assert value not in output
    assert main([*args, "--context"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "shown" not in data
    assert ["Python", "Built payment APIs in Python on AWS"] in data["examples"]
    assert len(data["examples"]) <= 3
    with Store(home / "hirejutsu.db") as store:
        assert store.history(1) == events
    assert not (home / "reports").exists()


def test_unknown_job_and_missing_resume_produce_short_answers(home, capsys):
    (home / "resume.txt").unlink()
    args = ["--home", str(home), "agent", "prep"]
    assert main([*args, "99"]) == 1
    assert json.loads(capsys.readouterr().out) == {"error": "unknown_job"}
    assert main([*args, "1", "--context"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"id", "basis", "questions"}
    assert data["basis"] == "unavailable"
