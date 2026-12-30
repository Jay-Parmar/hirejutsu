"""Application inbox API against saved picks."""

import json
from datetime import date, datetime, timezone

from hirejutsu import applications
from hirejutsu.app import App
from hirejutsu.models import Job, Match
from hirejutsu.store import Store
from hirejutsu.ui.api.applications import PAGE_SIZE, inbox
from hirejutsu.ui.routes import Request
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


def test_inbox_search_and_paging_keep_reads_bounded(home):
    app = App(home)
    with app.store as store:
        jobs = [Job("lever", str(i), f"Engineer {i}", "Old", f"https://jobs.lever.co/old/{i}",
                    location="Pune", description="x" * 2000) for i in range(500)]
        store.upsert_jobs(jobs, datetime.now(timezone.utc))
        store.record_picks(date.today(), [Match(store.get_job(n), 0.8) for n in (1, 3)])
        with store.conn:
            store.conn.executemany("INSERT INTO application_plans(job_id,plan,result) VALUES (?,?,?)",
                                   [(n, '{"portal":"lever"}', '{"status":"prepared"}') for n in range(4, 504)])
        queries = []
        store.conn.set_trace_callback(queries.append)
        first = inbox(Request(app, {}, {}, {}))
        store.conn.set_trace_callback(None)
        assert len(queries) <= 5
        assert first["counts"] == {"all": 502, "prepare": 1, "manual": 1, "fill": 500,
                                   "attention": 0, "review": 0, "changed": 0}
        assert len(first["items"]) == PAGE_SIZE
        assert [item["id"] for item in first["items"][:3]] == [1, 3, 4]
        assert first["items"][0]["score"] == 0.8
        assert "xxxx" not in json.dumps(first)
        page = inbox(Request(app, {}, {"q": "PUNE lever", "stage": "fill", "page": "2"}, {}))
        assert page["counts"]["all"] == 500
        assert page["items"][0]["id"] == 4 + PAGE_SIZE
        exact = inbox(Request(app, {}, {"q": "#5", "page": "99"}, {}))
        assert exact["page"] == exact["pages"] == 1
        assert [item["id"] for item in exact["items"]] == [5]


def test_inbox_flags_changed_plans_without_returning_applicant_data(home):
    with AppClient(home) as client:
        client.post("/api/applications/1/prepare")
        card = client.get("/api/applications")["items"][0]
        assert card["changed"] == []
        assert card["destination"] == "https://jobs.lever.co/acme/backend/apply"
        (home / "applicant.yaml").write_text("first_name: Changed\n", encoding="utf-8")
        with Store(home / "hirejutsu.db") as store:
            store.upsert_jobs([Job("lever", "backend", "New role", "Acme", "https://careers.example.org/acme/other")],
                              datetime.now(timezone.utc))
        response = client.get("/api/applications?stage=changed")
        assert response["counts"]["changed"] == 1
        assert response["counts"]["fill"] == 0
        [updated] = response["items"]
        assert updated["status"] == "changed"
        assert updated["changed"] == ["destination", "posting", "applicant"]
        assert updated["plan_revision"] == card["plan_revision"]
        assert "Changed" not in str(updated)
        for bad in ("stage=missing", "page=0", "page=-1", "page=1000000", "q=" + "a" * 257):
            assert client.send("GET", f"/api/applications?{bad}").status == 400


def test_changed_posting_compares_the_prepared_version_without_growing_the_plan(home):
    app = App(home)
    with app.store as store:
        job = store.get_job(1)
        prefix = "About the company. " * 400 + "\nRequirements\n" + "Django, " * 45
        job.description = prefix + "3 years of Python. " + "Additional details. " * 500
        job.location = "Pune"
        store.upsert_jobs([job], datetime.now(timezone.utc))
        prepared = applications.prepare(app, 1)
        assert "snapshot" not in store.application(1)
        assert "Python" not in str(prepared)
        assert applications.prepare(app, 1) == prepared
        size = store.conn.execute("SELECT length(snapshot) FROM prepared_postings WHERE job_id = 1").fetchone()[0]
        assert size < 5000
        job.description = job.description.replace("3 years", "5 years")
        job.title = "Senior Backend Engineer"
        job.location = "Hyderabad"
        store.upsert_jobs([job], datetime.now(timezone.utc))
        updated = inbox(Request(app, {}, {}, {}))["items"][0]
        assert updated["changed"] == ["posting"]
        title, place, text = updated["posting_changes"]
        assert title == {"field": "title", "before": "Backend Engineer", "after": "Senior Backend Engineer"}
        assert place == {"field": "location", "before": "Pune", "after": "Hyderabad"}
        assert "3 years of Python" in text["before"]
        assert "5 years of Python" in text["after"]
        assert len(text["before"]) <= 246 and len(text["after"]) <= 246
        applications.prepare(app, 1)
        assert inbox(Request(app, {}, {}, {}))["items"][0]["posting_changes"] == []
        assert store.conn.execute("SELECT count(*) FROM prepared_postings").fetchone()[0] == 1


def test_a_legacy_plan_keeps_its_result_when_the_excerpt_is_first_saved(home):
    app = App(home)
    with app.store as store:
        job = store.get_job(1)
        plan, _ = applications.make_plan(app, job)
        store.prepare_application(1, plan)
        assert store.claim_application(1, plan)
        store.finish_application(1, {"status": "ready_for_review"})
        store.release_application(1)
        saved = store.application(1)
        assert applications.prepare(app, 1) == saved
        assert store.conn.execute("SELECT count(*) FROM prepared_postings").fetchone()[0] == 1
