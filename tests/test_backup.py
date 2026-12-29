import json
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml

from hirejutsu.app import App
from hirejutsu.backup import backup, restore
from hirejutsu.cli import main
from hirejutsu.commands.data import cleanup
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job, Match
from hirejutsu.report import markdown
from hirejutsu.store import Store


def test_clean_preview_matches_write_and_keeps_history(tmp_path):
    app = App(tmp_path)
    folder = tmp_path / "reports"
    folder.mkdir()
    daily = folder / "2021-01-02.md"
    daily.write_text(markdown([Match(Job("demo", "a", "Dev", "Acme", "https://x", id=1), 0.5)],
                              date(2021, 1, 2)), encoding="utf-8")
    size = daily.stat().st_size
    notes = folder / "2021-01-03.md"
    notes.write_text("My notes")
    other = folder / "2021-01-02.notes"
    other.touch()
    with app.store as store:
        jobs = [Job("lever", str(i), "Test", "Example", f"https://example.org/{i}") for i in range(4)]
        store.upsert_jobs(jobs, datetime.now(timezone.utc) - timedelta(days=91))
        store.add_note(1, "keep")
        store.prepare_application(2, {"portal": "lever"})
        store.set_status(3, "applied")
        store.save_ai_reply(1, "email", "key", "test")
        with store.conn:
            store.conn.execute("UPDATE ai_replies SET created_at = '2021-01-02'")
        preview = cleanup(app, 90, False)
        assert preview == {"jobs": 1, "expired_replies": 1, "reports": 1, "report_bytes": size, "written": False}
        assert daily.exists() and store.get_job(4)
        assert cleanup(app, 90, True) == {**preview, "written": True}
        assert not daily.exists() and other.exists() and notes.read_text() == "My notes"
        assert [store.get_job(i).id for i in (1, 2, 3)] == [1, 2, 3]
        assert store.get_job(4) is None
        assert cleanup(app, 90, False)["expired_replies"] == 0


def test_snapshot_round_trip_excludes_sessions_and_provider_data(tmp_path):
    home, saved, restored = (tmp_path / name for name in ("profile", "copy", "restored"))
    home.mkdir()
    (home / "config.yaml").write_text(
        "resume: me.txt\nresumes: [../external.pdf]\nranking: {top: 8}\n"
        "ai: {base_url: private}\nsources: {lever: {enabled: true, api_key: private}}\n", encoding="utf-8")
    (home / "me.txt").write_text("Example")
    (home / "browser").mkdir()
    (home / "browser" / "cookies").write_text("private")
    (home / "applicant.yaml").write_text("first_name: Example")
    (home / "tailored").mkdir()
    (home / "tailored" / "Example.docx").write_bytes(b"example")
    (tmp_path / "external.pdf").write_bytes(b"private")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("lever", "a", "Developer", "Example", "https://example.org")], datetime.now(timezone.utc))
        store.prepare_application(1, {"resume": "private"})
        store.save_ai_reply(1, "email", "test", "private")
        store.set_status(1, "applied")
        assert main(["--home", str(home), "data", "backup", str(saved)]) == 0
        assert not saved.exists()
        assert main(["--home", str(home), "data", "backup", str(saved), "--write"]) == 0
    assert all(b"private" not in path.read_bytes() for path in saved.rglob("*") if path.is_file())
    assert not restore(saved, restored, False)["written"]
    assert not restored.exists()
    assert restore(saved, restored, True)["written"]
    with Store(restored / "hirejutsu.db") as db:
        assert db.get_job(1).status == "applied"
        assert db.history(1)[0][0] == "applied"
        assert not db.application_plans()
    config = yaml.safe_load((restored / "config.yaml").read_text(encoding="utf-8"))
    assert config["ranking"]["top"] == 8
    assert (restored / config["resume"]).read_text() == "Example"
    assert (restored / "tailored" / "Example.docx").read_bytes() == b"example"
    assert not (restored / "browser").exists()
    with pytest.raises(HirejutsuError):
        restore(saved, restored, True)


def test_restore_does_not_publish_a_damaged_or_invalid_snapshot(tmp_path):
    app = App(tmp_path / "home")
    saved = tmp_path / "backup"
    with app.store:
        backup(app, saved, True)
    target = tmp_path / "new"
    (saved / "config.yaml").write_text("changed")
    with pytest.raises(HirejutsuError, match="changed"):
        restore(saved, target, True)
    assert not target.exists()
    path = saved / "snapshot.json"
    data = json.loads(path.read_text())
    data["files"]["../outside.txt"] = "no"
    path.write_text(json.dumps(data))
    with pytest.raises(HirejutsuError, match="Invalid"):
        restore(saved, target, True)
    assert not target.exists()
