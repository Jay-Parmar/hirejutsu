"""Review only local, unmodified LinkedIn drafts."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from uiclient import AppClient

from hirejutsu import outreach
from hirejutsu.app import App
from hirejutsu.applicant import Applicant
from hirejutsu.config import Config
from hirejutsu.contacts import Contact
from hirejutsu.models import Job, Match, Profile
from hirejutsu.store import Store

PATH = "/api/outreach/linkedin"
SENT = PATH + "/sent"
NOW = datetime(2026, 11, 5, tzinfo=timezone.utc)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(App, "client", property(lambda _: pytest.fail("Review must work offline")))
    with AppClient(tmp_path) as client:
        yield client


@pytest.fixture
def files(tmp_path):
    config = Config({}, tmp_path)
    resume = tmp_path / "private-copy.pdf"
    resume.write_bytes(b"%PDF-1.7 local resume")
    listing = Job("linkedin", "44", "Engineer", "Acme", "https://linkedin.com/jobs/view/44",
                  description="Apply via jobs@acme.com", tags=["hidden metadata"])
    other = Job("linkedin", "55", "Manager", "Acme", "https://linkedin.com/jobs/view/55")
    with Store(config.db_path) as store:
        store.upsert_jobs([listing, other], NOW)
        store.add_note(2, "Emailed jobs@acme.com", at=NOW)
        store.add_note(1, "A private note")
        drafts = [
            outreach.draft(Match(job, 0.9), [Contact("jobs@acme.com", "job post", "stated"),
                                           Contact("hr@acme.com", "https://acme.com/jobs", "site")],
                           [], Profile(), Applicant(), outreach.load_settings(config))
            for job in store.find_jobs()
        ]
    return outreach.save_linkedin_drafts(drafts, config, NOW, resume_path=resume)


def selection(client):
    report = client.get(PATH)
    item = next(row for row in report["companies"][0]["drafts"] if row["job_id"] == 1 and row["to"] == "jobs@acme.com")
    return {"batch": report["batch"], "id": item["id"], "confirmed": True}


def test_empty_profile_and_unregistered_manifests_stay_empty(client, tmp_path):
    folder = tmp_path / "reports" / "linkedin-outreach-20261105-000000"
    folder.mkdir(parents=True)
    (folder / "drafts.json").write_text('{"drafts": [{"email": "untrusted@acme.test"}]}')
    assert client.get(PATH)["companies"] == []
    assert client.send("GET", PATH + "?batch=" + folder.name).status == 400
    assert client.send("GET", PATH + "?batch=../invalid").status == 400


def test_review_groups_by_company_and_omits_profile_paths(files, client, tmp_path):
    report = client.get(PATH)
    assert [group["company"] for group in report["companies"]] == ["Acme"]
    assert report["count"] == "3 to review"
    assert all(secret not in str(report) for secret in (tmp_path.name, "hidden metadata", "A private note", "emails/"))
    rows = report["companies"][0]["drafts"]
    assert len(rows) == 4
    jobs = next(row for row in rows if row["job_id"] == 1 and row["to"] == "jobs@acme.com")
    assert jobs["resume"] == "private-copy.pdf"
    assert jobs["filename"] in [path.name for path in files[4:]]
    assert outreach.ATTACHED_REFERRAL in jobs["text"]
    assert outreach.REFERRAL in jobs["copy_text"] and "I've attached" not in jobs["copy_text"]
    assert jobs["origin"] == "Job post"
    assert jobs["source"] == "https://linkedin.com/jobs/view/44"
    assert jobs["previous"] and not jobs["sent"]
    hr = next(row for row in rows if row["job_id"] == 2 and row["to"] == "hr@acme.com")
    assert hr["source"] == "https://acme.com/jobs"
    assert hr["others"] == ["jobs@acme.com"]
    assert hr["resume"] == ""
    assert hr["copy_text"] == hr["text"]
    assert "Confirm" in hr["evidence"]
    outreach.save_linkedin_drafts([], Config({}, tmp_path), NOW)
    assert client.get(PATH)["companies"] == []
    assert client.get(PATH + "?batch=" + report["batch"])["companies"] == report["companies"]


def test_only_confirmed_original_recipients_can_be_recorded_once(files, client, tmp_path):
    body = selection(client)
    for invalid in ({"confirmed": False}, {"confirmed": 1}, {"id": "not-a-draft"}, {"batch": "../other"},
                    {"to": "wrong@example.com"}):
        assert client.send("POST", SENT, {**body, **invalid}).status == 400
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: client.send("POST", SENT, body), range(2)))
    assert sorted(response.status for response in responses) == [200, 400]
    with Store(tmp_path / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"
        assert [note for _, _, note in store.history(1)] == ["A private note", "Emailed jobs@acme.com"]
    assert client.get(PATH)["count"] == "2 to review"


def test_send_on_an_alias_also_blocks_an_old_export(files, client, tmp_path):
    body = selection(client)
    alias = Job("manual", "pasted", "Engineer", "Acme", "https://in.linkedin.com/jobs/view/engineer-44?trk=feed")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([alias], NOW)
        store.add_note(3, "Emailed JOBS@ACME.COM")
    assert client.get(PATH)["count"] == "2 to review"
    assert client.send("POST", SENT, body).status == 400


def test_recording_one_recipient_keeps_other_drafts_for_the_same_domain(files, client):
    body = selection(client)
    assert client.send("POST", SENT, body).status == 200
    rows = client.get(PATH)["companies"][0]["drafts"]
    other = next(row for row in rows if row["job_id"] == 1 and row["to"] == "hr@acme.com")
    assert not other["sent"] and other["others"] == ["jobs@acme.com"]
    assert client.send("POST", SENT, {**body, "id": other["id"]}).status == 200
    assert client.get(PATH)["count"] == "1 to review"


@pytest.mark.parametrize("missing", [True, False])
def test_damaged_emails_are_hidden_before_review_and_blocked_at_confirmation(files, client, missing):
    body = selection(client)
    drafts = client.get(PATH)["companies"][0]["drafts"]
    selected = next(row for row in drafts if row["id"] == body["id"])
    path = next(path for path in files[4:] if path.name == selected["filename"])
    if missing:
        path.unlink()
    else:
        contents = path.read_bytes()
        path.write_bytes(contents[:-1] + b"!")
    report = client.get(PATH)
    assert "email files" in report["problem"] and report["count"] == "2 to review"
    assert [row for row in drafts if row != selected] == report["companies"][0]["drafts"]
    assert client.send("POST", SENT, body).status == 400


@pytest.mark.parametrize("change", ["description", "location", "skipped", "applied", "alias"])
def test_old_drafts_cannot_be_used_after_a_job_changes(files, client, tmp_path, change):
    body = selection(client)
    with Store(tmp_path / "hirejutsu.db") as store:
        job = store.get_job(1)
        if change in ("description", "location"):
            setattr(job, change, "Updated posting")
            store.upsert_jobs([job], NOW)
        elif change == "alias":
            alias = Job("manual", "shared", "Engineer", "Acme", "https://in.linkedin.com/jobs/view/engineer-44")
            store.upsert_jobs([alias], NOW)
            store.set_status(3, "applied")
            store.set_status(3, "saved")
        else:
            store.set_status(1, change)
    report = client.get(PATH)
    assert report["problem"] and report["count"] == "1 to review"
    assert all(item["job_id"] != 1 for item in report["companies"][0]["drafts"])
    assert client.send("POST", SENT, body).status == 400


def test_existing_sends_survive_a_changed_posting_and_removed_message(files, client, tmp_path):
    body = selection(client)
    assert client.send("POST", SENT, body).status == 200
    with Store(tmp_path / "hirejutsu.db") as store:
        job = store.get_job(1)
        job.company = "New company"
        store.upsert_jobs([job], NOW)
        store.set_status(1, "skipped")
    for path in files[4:]:
        path.unlink()
    report = client.get(PATH)
    assert report["count"] == "0 to review"
    [original] = report["companies"]
    assert original["company"] == "Acme"
    assert {item["job_id"] for item in original["drafts"] if item["sent"]} == {1, 2}


@pytest.mark.parametrize("change", ["job", "manifest", "email"])
def test_confirmation_rechecks_the_export_and_live_job(files, client, tmp_path, change):
    body = selection(client)
    if change == "job":
        with Store(tmp_path / "hirejutsu.db") as store:
            job = store.get_job(1)
            job.company = "Another company"
            store.upsert_jobs([job], NOW)
    elif change == "manifest":
        files[2].write_text('{"workflow":"linkedin-outreach","drafts_only":true,"drafts":[]}')
        assert client.get(PATH)["problem"]
    else:
        for path in files[4:]:
            path.write_bytes(b"modified email")
    assert client.send("POST", SENT, body).status == 400
    with Store(tmp_path / "hirejutsu.db") as store:
        assert [note for _, _, note in store.history(1)] == ["A private note"]
