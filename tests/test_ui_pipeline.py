"""Board changes use the same guarded history as the other screens."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.models import Job
from hirejutsu.store import Store
from uiclient import AppClient

NOW = datetime.now(timezone.utc)
ROUND = {"round": "Pairing", "starts_at": (NOW + timedelta(days=1)).isoformat(), "note": "Ask about review"}


@pytest.fixture
def home(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("test", str(i), f"Role {i}", name, f"https://example.org/{i}", description="Long post")
                           for i, name in enumerate(["Acme", "Acme India Pvt Ltd", "Acme Travel", "Nova"], 1)], NOW)
        store.set_status(1, "saved")
        store.set_status(2, "applied")
        store.set_status(3, "skipped")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def card(client, job_id):
    return client.get(f"/api/pipeline/{job_id}")["job"]


def move(client, job_id, status):
    return client.post(f"/api/pipeline/{job_id}/move", {
        "confirmed": True, "revision": card(client, job_id)["revision"], "status": status,
    })


def test_board_has_only_tracked_roles_and_limits_moves(client, home):
    board = client.get("/api/pipeline")
    assert [job["id"] for job in board["jobs"]] == [2, 1]
    saved = board["jobs"][1]
    assert saved["moves"] == ["applied"]
    assert not {"description", "url", "note"} & saved.keys()
    body = {"revision": saved["revision"], "status": "applied"}
    for changes in [{}, {"confirmed": 1}, {"confirmed": True, "status": "offer"}]:
        assert client.send("POST", "/api/pipeline/1/move", {**body, **changes}).status == 400
    body["confirmed"] = True
    client.post("/api/pipeline/1/move", body)
    assert client.send("POST", "/api/pipeline/1/move", body).status == 409
    with Store(home / "hirejutsu.db") as store:
        assert len(store.receipts(1)) == 1
        assert not store.receipts(1)[0]["confirmed"]
    move(client, 1, "interview")
    move(client, 1, "offer")
    move(client, 1, "saved")
    assert not card(client, 1)["moves"]
    events = client.get("/api/pipeline/1")["events"]
    assert [e["status"] for e in events] == ["saved", "offer", "interview", "applied", "saved"]
    assert client.send("GET", "/api/pipeline/999").status == 404


def test_running_plan_and_stale_notes_block_moves(client, home):
    with Store(home / "hirejutsu.db") as store:
        store.prepare_application(1, {})
        assert store.claim_application(1, {})
    job = card(client, 1)
    assert not job["moves"]
    body = {"revision": job["revision"], "status": "applied", "confirmed": True}
    assert client.send("POST", "/api/pipeline/1/move", body).status == 400
    with Store(home / "hirejutsu.db") as store:
        store.release_application(1)
        body["revision"] = card(client, 1)["revision"]
        store.add_note(1, "Check the deadline")
    assert client.send("POST", "/api/pipeline/1/move", body).status == 409
    assert card(client, 1)["status"] == "saved"


def test_schedule_replace_cancel_and_decline(client):
    def schedule(**values):
        body = {**ROUND, **values, "revision": card(client, 2)["revision"]}
        return client.post("/api/pipeline/2/rounds", body)["id"]

    original = schedule()
    assert card(client, 2)["status"] == "interview"
    rescheduled = schedule(round="Pair programming", replaces=original)
    board = client.get("/api/pipeline")
    assert [r["id"] for r in board["upcoming"]] == [rescheduled]
    assert "note" not in board["upcoming"][0]
    detail = client.get("/api/pipeline/2")
    assert detail["upcoming"][0]["note"] == ROUND["note"]
    client.post(f"/api/pipeline/2/rounds/{rescheduled}/cancel", {"revision": detail["job"]["revision"]})
    assert client.get("/api/pipeline")["upcoming"] == []
    schedule()
    move(client, 2, "rejected")
    assert not client.get("/api/pipeline")["upcoming"]
    assert client.get("/api/pipeline/2")["events"][0]["kind"] == "rejected"


def test_validation_for_dates_and_replacements(client):
    body = {**ROUND, "revision": card(client, 2)["revision"]}
    for change in [{"round": ""}, {"starts_at": "bad"}, {"starts_at": "2040-03-09T14:00"},
                   {"starts_at": "2025-09-01T00:00:00Z"}, {"replaces": True}, {"note": 42}]:
        assert client.send("POST", "/api/pipeline/2/rounds", {**body, **change}).status == 400
    assert card(client, 2)["status"] == "applied"
    assert client.send("POST", "/api/pipeline/2/rounds", {**body, "revision": "old"}).status == 409


def test_employer_history_matches_whole_names_and_only_shares_conversations(home, client):
    with Store(home / "hirejutsu.db") as store:
        store.add_note(1, "Asked Dev for a referral")
        store.add_note(2, "Emailed hr@example.org")
        store.add_note(2, "Reply from hr@example.org")
        store.add_note(2, "Personal note")
        store.add_note(3, "Emailed travel@example.org")
    data = client.get("/api/pipeline/1")
    assert [role["id"] for role in data["employer"]["roles"]] == [2]
    assert [(c["id"], c["kind"]) for c in data["employer"]["contacts"]] == [
        (2, "Reply"), (2, "Email"), (1, "Referral")
    ]
    assert data["events"][0]["kind"] == "Referral"
