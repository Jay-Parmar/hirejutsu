import json
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml

from hirejutsu.app import App
from hirejutsu.backup import backup, digest, restore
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
    preview = restore(saved, restored, False)
    assert preview == {"written": False, "files": 5, "resume": True, "jobs": 1, "picks": 0, "events": 1}
    assert not restored.exists()
    assert restore(saved, restored, True) == {**preview, "written": True}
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


def test_preview_leaves_both_homes_untouched_and_existing_folders_are_refused(tmp_path):
    app = App(tmp_path / "empty")
    saved = tmp_path / "saved"
    preview = backup(app, saved, False)
    assert preview["jobs"] == preview["events"] == 0 and not preview["resume"]
    assert not app.home.exists() and not saved.exists()
    assert backup(app, saved, True) == {**preview, "written": True}
    assert not app.home.exists()
    present = tmp_path / "used"
    present.mkdir()
    original = present / "config.yaml"
    original.write_text("keep")
    with pytest.raises(HirejutsuError):
        backup(app, present, True)
    with pytest.raises(HirejutsuError):
        restore(saved, present, True)
    assert original.read_text() == "keep"


def test_live_wal_is_included_in_the_read_only_preview_and_snapshot(tmp_path):
    app = App(tmp_path / "home")
    saved = tmp_path / "saved"
    with app.store as db:
        db.conn.execute("PRAGMA journal_mode = WAL")
        db.upsert_jobs([Job("demo", "1", "Dev", "Acme", "https://example.org")], datetime.now(timezone.utc))
        db.add_note(1, "Call on Friday")
        db.record_picks(date.today(), [Match(db.get_job(1), 0.7)])
        preview = backup(app, saved, False)
        assert preview["jobs"] == preview["picks"] == preview["events"] == 1
        assert backup(app, saved, True) == {**preview, "written": True}
        assert db.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert not (saved / "hirejutsu.db-wal").exists()
    restored = tmp_path / "restored"
    restore(saved, restored, True)
    with Store(restored / "hirejutsu.db") as db:
        assert db.history(1)[0][2] == "Call on Friday"
        assert db.picks(date.today())[0].score == 0.7


@pytest.mark.parametrize("name", [
    "unknown.txt", "tailored/aux.docx", "tailored/../config.yaml", "tailored-index/credentials.json",
    "tailored/file.txt", "tailored/" + "a" * 260 + ".docx", "resume-2.yaml", "tailored/Resume.docx:details",
])
def test_restore_rejects_files_outside_the_profile_layout(tmp_path, name):
    saved = tmp_path / "saved"
    backup(App(tmp_path / "home"), saved, True)
    manifest = saved / "snapshot.json"
    data = json.loads(manifest.read_text())
    data["files"][name] = "0" * 64
    manifest.write_text(json.dumps(data))
    with pytest.raises(HirejutsuError, match="Invalid snapshot file"):
        restore(saved, tmp_path / "restored", False)


@pytest.mark.parametrize("file", ["config.yaml", "hirejutsu.db"])
def test_verify_contents_even_with_matching_hashes(tmp_path, file):
    saved, restored = tmp_path / "saved", tmp_path / "restored"
    backup(App(tmp_path / "home"), saved, True)
    if file == "config.yaml":
        data = yaml.safe_load((saved / file).read_text())
        data["resume"] = "../other/resume.pdf"
        (saved / file).write_text(yaml.safe_dump(data))
    else:
        (saved / file).write_bytes(b"wrong database")
    manifest = saved / "snapshot.json"
    data = json.loads(manifest.read_text())
    data["files"][file] = digest(saved / file)
    manifest.write_text(json.dumps(data))
    for write in [False, True]:
        with pytest.raises(HirejutsuError, match="settings|database"):
            restore(saved, restored, write)
        assert not restored.exists()
