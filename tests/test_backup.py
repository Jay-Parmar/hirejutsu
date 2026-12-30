import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml

from hirejutsu.app import App
from hirejutsu.applications import attachment
from hirejutsu.backup import backup, digest, restore
from hirejutsu.cli import main
from hirejutsu.commands.data import cleanup
from hirejutsu.commands.prep import build_pack, preview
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


def test_clean_skips_external_reports_and_does_not_initialize_a_profile(tmp_path):
    home = tmp_path / "profile"
    app = App(home)
    assert cleanup(app, 90, False)["jobs"] == 0
    assert not home.exists()
    home.mkdir()
    (home / "config.yaml").write_text("reports_dir: ../external\n")
    external = tmp_path / "external"
    external.mkdir()
    daily = external / "2020-02-02.md"
    daily.write_text("# Job picks for 2020-02-02\n")
    assert cleanup(App(home), 90, True)["reports"] == 0
    assert daily.exists()
    assert not (home / "hirejutsu.db").exists()


def test_clean_refuses_a_linked_database(tmp_path):
    home = tmp_path / "profile"
    home.mkdir()
    outside = tmp_path / "unrelated.db"
    with Store(outside) as db:
        db.upsert_jobs([Job("demo", "a", "Dev", "Acme", "https://x")], datetime.now(timezone.utc) - timedelta(days=95))
    try:
        (home / "hirejutsu.db").hardlink_to(outside)
    except OSError:
        pytest.skip("Hard links unavailable")
    with pytest.raises(HirejutsuError, match="linked"):
        cleanup(App(home), 90, True)
    with Store(outside) as db:
        assert db.get_job(1) is not None


def test_snapshot_round_trip_excludes_sessions_and_provider_data(tmp_path):
    home, saved, restored = (tmp_path / name for name in ("profile", "copy", "restored"))
    home.mkdir()
    (home / "config.yaml").write_text(
        "resume: me.txt\nresumes: [../external.pdf]\nranking: {top: 8}\n"
        "goals: {reviews: 9, applications: 3, other: private}\n"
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
    assert config["goals"] == {"reviews": 9, "applications": 3}
    assert (restored / config["resume"]).read_text() == "Example"
    assert (restored / "tailored" / "Example.docx").read_bytes() == b"example"
    assert not (restored / "browser").exists()
    with pytest.raises(HirejutsuError):
        restore(saved, restored, True)


@pytest.mark.parametrize("submitted", ["general.txt", "backend.txt"])
def test_restored_practice_uses_the_confirmed_resume_after_renaming(tmp_path, submitted):
    home, saved, restored = (tmp_path / name for name in ("home", "saved", "restored"))
    home.mkdir()
    (home / "config.yaml").write_text("resume: general.txt\nresumes: [backend.txt]\n")
    (home / "general.txt").write_text("Built Python services on AWS")
    (home / "backend.txt").write_text("Deployed Kubernetes clusters")
    job = Job("demo", "1", "Developer", "Acme", "https://example.org", description="Python, AWS and Kubernetes")
    plan = {"portal": "demo", "job_key": job.key, "url": job.url, "resume": attachment(home / submitted)}
    app = App(home)
    with app.store as store:
        store.upsert_jobs([job], datetime.now(timezone.utc))
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "ready_for_review"})
        store.release_application(1)
        store.set_status(1, "applied", confirm_plan=plan)
        expected = preview(app, store.get_job(1))
        assert expected.basis == "submitted" and expected.examples
        backup(app, saved, True)
    restore(saved, restored, True)
    copy = App(restored)
    with copy.store as store:
        job = store.get_job(1)
        assert store.receipts(1)[0]["attachments"]["resume"]["name"] == submitted
        assert not (restored / submitted).exists()
        assert preview(copy, job) == expected
        assert build_pack(copy, job).practice == expected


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


def test_copy_drops_provider_explanations_and_preserves_pick_history(tmp_path):
    home, saved, restored = (tmp_path / name for name in ("home", "saved", "restored"))
    app = App(home)
    local = ["Skills: Python", "Title: AI: team"]
    reasons = ["AI: private-marker", *local]
    with app.store as store:
        store.upsert_jobs([Job("demo", "1", "Dev", "Acme", "https://example.org")], datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(1), 0.8, reasons)])
        backup(app, saved, True)
        assert store.picks(date.today())[0].reasons == reasons
    database = saved / "hirejutsu.db"
    assert b"private-marker" not in database.read_bytes()
    with closing(sqlite3.connect(database)) as db, db:
        assert json.loads(db.execute("SELECT reasons FROM picks").fetchone()[0]) == local
        # Simulate an older backup which still includes the provider text.
        db.execute("UPDATE picks SET reasons = ?", (json.dumps(reasons),))
    manifest = saved / "snapshot.json"
    data = json.loads(manifest.read_text())
    data["files"][database.name] = digest(database)
    manifest.write_text(json.dumps(data))
    restore(saved, restored, True)
    assert b"private-marker" not in (restored / database.name).read_bytes()
    with Store(restored / database.name) as store:
        pick = store.picks(date.today())[0]
        assert pick.reasons == local and pick.score == 0.8


@pytest.mark.parametrize("url", [
    "https://user:private-marker@example.org/jobs",
    "https://example.org/jobs?access_token=private-marker",
    "https://example.org/jobs#api%5Fkey=private-marker",
    "https://example.org/jobs?ref=apply&X-Amz-Signature=private-marker",
    "https://boards.greenhouse.io/embed/job_app?token=123&auth=private-marker",
])
def test_private_posting_links_block_preview_and_write(tmp_path, url):
    app = App(tmp_path / "home")
    saved = tmp_path / "saved"
    with app.store as store:
        store.upsert_jobs([Job("demo", "1", "Dev", "Acme", url)], datetime.now(timezone.utc))
        for write in (False, True):
            with pytest.raises(HirejutsuError, match="private link") as error:
                backup(app, saved, write)
            assert "private-marker" not in str(error.value)
            assert not saved.exists()
        assert store.get_job(1).url == url


def test_receipt_links_are_checked_independently_of_current_postings(tmp_path):
    home, saved, restored = (tmp_path / name for name in ("home", "saved", "restored"))
    app = App(home)
    url = "https://boards.greenhouse.io/embed/job_app?token=123"
    plan = {"portal": "greenhouse", "job_key": "demo:1", "url": url,
            "resume": {"path": "resume.pdf", "sha256": "a" * 64}}
    with app.store as store:
        store.upsert_jobs([Job("demo", "1", "Dev", "Acme", url)], datetime.now(timezone.utc))
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "ready_for_review"})
        store.release_application(1)
        store.set_status(1, "applied", confirm_plan=plan)
        receipts = store.receipts(1)
        assert receipts[0]["confirmed"]
        backup(app, saved, True)
        restore(saved, restored, True)
        with Store(restored / "hirejutsu.db") as copy:
            assert copy.receipts(1) == receipts and copy.get_job(1).url == url
        with store.conn:
            store.conn.execute("UPDATE application_receipts SET url = 'https://example.org/?password=private-marker'")
        with pytest.raises(HirejutsuError, match="private link"):
            backup(app, tmp_path / "unsafe", True)
        assert not (tmp_path / "unsafe").exists()


def test_restore_refuses_private_links_in_old_snapshots(tmp_path):
    app = App(tmp_path / "home")
    saved, restored = tmp_path / "saved", tmp_path / "restored"
    with app.store as store:
        store.upsert_jobs([Job("demo", "1", "Dev", "Acme", "https://example.org")], datetime.now(timezone.utc))
        backup(app, saved, True)
    database = saved / "hirejutsu.db"
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE jobs SET url = 'https://example.org/?key=private-marker'")
    manifest = saved / "snapshot.json"
    data = json.loads(manifest.read_text())
    data["files"][database.name] = digest(database)
    manifest.write_text(json.dumps(data))
    for write in (False, True):
        with pytest.raises(HirejutsuError, match="private link"):
            restore(saved, restored, write)
        assert not restored.exists()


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


def test_private_settings_and_unrelated_files_stay_out_of_the_copy(tmp_path):
    home, saved = tmp_path / "home", tmp_path / "saved"
    home.mkdir()
    (home / "config.yaml").write_text(
        "resume: browser/session.txt\nresumes: [alternate.md, sessions/login.txt, logs/run.txt]\n"
        "workday: {profile_folder: sessions}\n"
        "profile: {skills: [Python], credentials: secret-marker}\n"
        "sources: {greenhouse: {enabled: true, workers: 2, custom: secret-marker}}\n"
        "referrals: {search_key_env: secret-marker}\n"
        "notify: {email: {password: secret-marker}}\n", encoding="utf-8")
    for name in ("browser/session.txt", "sessions/login.txt", "logs/run.txt", "tailored-index/login.json"):
        path = home / name
        path.parent.mkdir()
        path.write_text("secret-marker")
    (home / "alternate.md").write_text("Developer")
    (home / "applicant.yaml").write_text(
        "first_name: Example\n# secret-marker\nanswers: {notice_period: 1, auth_key: secret-marker}\n"
        "links: {github: 'https://example.org/person', portfolio: 'https://example.org/a?key=secret-marker'}\n")
    (home / "Connections.csv").write_text(
        "First Name,Last Name,Company,Unrelated\nJane,Example,Acme,secret-marker\n")
    (home / "tailored").mkdir()
    for suffix in (".docx", ".md"):
        (home / "tailored" / f"Resume_Example_2026-01-01{suffix}").write_bytes(b"Document")
    (home / "tailored" / "notes.txt").write_text("secret-marker")
    result = backup(App(home), saved, True)
    assert not result["resume"] and result["skipped"] == 4
    assert all(b"secret-marker" not in path.read_bytes() for path in saved.rglob("*") if path.is_file())
    config = yaml.safe_load((saved / "config.yaml").read_text())
    assert config["resumes"] == ["resume-1.md"] and config["sources"]["greenhouse"]["workers"] == 2
    details = yaml.safe_load((saved / "applicant.yaml").read_text())
    assert details["answers"] == {"notice_period": 1}
    assert details["links"]["github"] == "https://example.org/person"
    assert "Jane" in (saved / "Connections.csv").read_text(encoding="utf-8-sig")
    assert (saved / "tailored" / "Resume_Example_2026-01-01.md").read_bytes() == b"Document"


def test_config_cannot_be_copied_under_another_name(tmp_path):
    home, saved = tmp_path / "home", tmp_path / "saved"
    home.mkdir()
    config = home / "config.yaml"
    config.write_text("resume: alias.txt\napplicant: config.yaml\nai: {api_key: secret-marker}\n")
    try:
        (home / "alias.txt").hardlink_to(config)
    except OSError:
        pytest.skip("Hard links unavailable")
    result = backup(App(home), saved, True)
    assert result["skipped"] == 2
    assert not (saved / "applicant.yaml").exists()
    assert not (saved / "resume.txt").exists()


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
