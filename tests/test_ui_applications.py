"""Application inbox API against saved picks."""

from datetime import date, datetime, timezone

from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from test_applications_command import home
from uiclient import AppClient


def test_inbox_lists_open_picks_and_older_plans_without_private_inputs(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(job), 0.8) for job in (1, 3)])
    with AppClient(home) as client:
        assert client.send("POST", "/api/applications/1/fill", {}).status == 400
        assert client.post("/api/applications/2/prepare") == {}
        inbox = client.get("/api/applications")["items"]
        assert [(item["id"], item["status"]) for item in inbox] == [
            (1, "unprepared"), (3, "unsupported"), (2, "prepared"),
        ]
        assert inbox[-1]["resume"] == "resume.pdf"
        assert "applicant_revision" not in str(inbox)
        assert "asha@example.com" not in str(inbox)
        assert str(home) not in str(inbox)
        with Store(home / "hirejutsu.db") as store:
            assert store.application(1) is None
            store.set_status(2, "applied")
        assert [item["id"] for item in client.get("/api/applications")["items"]] == [1, 3]


def test_prepare_today_preserves_plans_and_ignores_unsupported_picks(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(date.today(), [Match(store.get_job(job), 0.8) for job in (1, 2, 3)])
        store.set_status(2, "skipped")
    with AppClient(home) as client:
        assert client.post("/api/applications/prepare") == {"prepared": 1, "issues": 0}
        assert client.post("/api/applications/prepare") == {"prepared": 0, "issues": 0}
        assert [(item["id"], item["status"]) for item in client.get("/api/applications")["items"]] == [
            (1, "prepared"), (3, "unsupported"),
        ]
        assert client.send("POST", "/api/applications/3/prepare", {}).status == 400


def test_inbox_prepares_hosted_greenhouse_and_leaves_embedded_forms_to_manual_fill(home):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("greenhouse", "1", "Data Engineer", "Acme", "https://job-boards.greenhouse.io/acme/jobs/1"),
            Job("greenhouse", "2", "Frontend Engineer", "Acme", "https://acme.example/careers?gh_jid=2"),
        ], datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(job), 0.8) for job in (4, 5)])
    with AppClient(home) as client:
        assert client.post("/api/applications/prepare") == {"prepared": 1, "issues": 0}
        assert [(item["portal"], item["status"]) for item in client.get("/api/applications")["items"]] == [
            ("greenhouse", "prepared"), ("", "unsupported"),
        ]
