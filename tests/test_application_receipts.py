"""A submission is recorded only by the applicant."""

from datetime import datetime, timedelta, timezone

import pytest

from hirejutsu.cli import main
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
JOB = Job("lever", "1", "Engineer", "Acme", "https://jobs.lever.co/acme/1")
PLAN = {
    "job_key": JOB.key,
    "portal": "lever",
    "url": JOB.url + "/apply",
    "resume": {"path": "private/one.pdf", "sha256": "a" * 64},
    "cover_letter": {"path": r"private\letter.docx", "sha256": "b" * 64},
    "applicant_revision": "private",
}


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([JOB], NOW)
        yield store


def review(store, plan=PLAN, status="ready_for_review"):
    store.prepare_application(1, plan)
    assert store.claim_application(1, plan)
    store.finish_application(1, {"status": status})
    store.release_application(1)


@pytest.mark.parametrize("status", ["ready_for_review", "needs_input"])
def test_confirmation_captures_the_reviewed_plan_once(store, status):
    review(store, status=status)
    assert store.receipts(1) == []
    store.set_status(1, "applied", at=NOW, confirm_plan=PLAN)
    with pytest.raises(HirejutsuError, match="open application"):
        store.set_status(1, "applied", at=NOW, confirm_plan=PLAN)
    [receipt] = store.receipts(1)
    assert receipt == {
        "job_id": 1, "attempt": 1, "job_key": JOB.key, "url": PLAN["url"], "at": NOW,
        "channel": "lever", "confirmed": True,
        "attachments": {
            "resume": {"name": "one.pdf", "sha256": "a" * 64},
            "cover_letter": {"name": "letter.docx", "sha256": "b" * 64},
        },
    }
    assert "private" not in str(receipt)
    store.set_status(1, "new", at=NOW)
    changed = {**PLAN, "resume": {"path": "two.pdf", "sha256": "c" * 64}, "cover_letter": None}
    review(store, changed)
    store.set_status(1, "applied", at=NOW, confirm_plan=changed)
    first, second = store.receipts(1)
    assert first == receipt
    assert second["attempt"] == 2
    assert second["attachments"] == {"resume": {"name": "two.pdf", "sha256": "c" * 64}}


@pytest.mark.parametrize("reset", ["new", "saved"])
@pytest.mark.parametrize("reviewed", ["ready_for_review", "needs_input"])
def test_one_review_can_only_confirm_one_attempt(store, reset, reviewed):
    review(store, status=reviewed)
    store.set_status(1, "applied", confirm_plan=PLAN)
    first = store.receipts(1)
    store.set_status(1, reset)
    assert store.prepare_application(1, PLAN)["result"] == {"status": "prepared"}
    with pytest.raises(HirejutsuError, match="reviewing"):
        store.set_status(1, "applied", confirm_plan=PLAN)
    assert store.receipts(1) == first
    assert store.get_job(1).status == reset
    review(store, status=reviewed)
    store.set_status(1, "applied", confirm_plan=PLAN)
    assert store.receipts(1)[:1] == first
    assert [row["attempt"] for row in store.receipts(1)] == [1, 2]


def test_saving_an_open_job_keeps_the_review(store):
    review(store)
    store.set_status(1, "saved")
    store.set_status(1, "applied", confirm_plan=PLAN)
    assert store.receipts(1)[0]["confirmed"]


def test_reset_waits_for_the_form_to_close(store):
    store.prepare_application(1, PLAN)
    assert store.claim_application(1, PLAN)
    store.set_status(1, "applied")
    with pytest.raises(HirejutsuError, match="running"):
        store.set_status(1, "saved")
    assert store.get_job(1).status == "applied"
    assert store.application(1)["running"]


def test_status_by_itself_never_claims_the_planned_documents_were_sent(store):
    review(store)
    store.set_status(1, "applied", at=NOW)
    [receipt] = store.receipts(1)
    assert receipt["confirmed"] is False
    assert receipt["attachments"]["resume"]["name"] == "one.pdf"
    assert receipt["url"] == JOB.url
    store.set_status(1, "new", at=NOW)
    assert store.prune(NOW + timedelta(days=10)) == 0
    assert store.receipts(1) == [receipt]


def test_marking_an_alias_by_id_cannot_duplicate_an_application(store):
    alias = Job("board", "other", "Engineer", "Acme", PLAN["url"])
    store.upsert_jobs([alias], NOW)
    store.set_status(1, "applied")
    with pytest.raises(HirejutsuError, match="job 1"):
        store.set_status(2, "applied")
    assert store.get_job(2).status == "new"
    assert store.history(2) == store.receipts(2) == []
    assert len(store.receipts(1)) == 1


def test_marking_applied_twice_requires_an_explicit_reset(store):
    store.set_status(1, "applied")
    with pytest.raises(HirejutsuError, match="already"):
        store.set_status(1, "applied")
    assert len(store.receipts(1)) == len(store.history(1)) == 1


def test_status_without_a_plan_keeps_the_original_posting(store):
    store.set_status(1, "applied", at=NOW)
    store.upsert_jobs([Job("lever", "1", "Other", "Acme", JOB.url + "/changed")], NOW + timedelta(days=1))
    [receipt] = store.receipts(1)
    assert receipt["url"] == JOB.url
    assert not receipt["attachments"] and not receipt["confirmed"]


def test_a_stale_revision_rolls_back_the_event_and_status(store):
    review(store)
    store.prepare_application(1, {**PLAN, "cover_letter": None})
    with pytest.raises(HirejutsuError, match="plan changed"):
        store.set_status(1, "applied", "via referral", confirm_plan=PLAN)
    assert store.history(1) == store.receipts(1) == []
    assert store.get_job(1).status == "new"
    assert store.get_job(1).note == ""


def test_confirmation_waits_for_review_and_window_close(store):
    store.prepare_application(1, PLAN)
    with pytest.raises(HirejutsuError, match="reviewing"):
        store.set_status(1, "applied", confirm_plan=PLAN)
    assert store.claim_application(1, PLAN)
    store.finish_application(1, {"status": "ready_for_review"})
    with pytest.raises(HirejutsuError, match="reviewing"):
        store.set_status(1, "applied", confirm_plan=PLAN)
    assert store.history(1) == []
    assert store.application(1)["running"]


def test_cli_confirmation_is_explicit_and_limited_to_one_reviewed_job(store, tmp_path, capsys):
    cli = ["--home", str(tmp_path)]
    assert main([*cli, "applied", "1", "--confirm-plan"]) == 2
    review(store)
    assert main([*cli, "applied", "1", "2", "--confirm-plan"]) == 2
    assert store.receipts(1) == []
    assert main([*cli, "applied", "1", "--confirm-plan"]) == 0
    assert store.receipts(1)[0]["confirmed"] is True
    assert main([*cli, "show", "1"]) == 0
    text = capsys.readouterr().out
    assert "Confirmed one.pdf, letter.docx" in text
    assert "private" not in text


def test_cli_status_alone_shows_the_files_as_planned_only(store, tmp_path, capsys):
    review(store)
    cli = ["--home", str(tmp_path)]
    assert main([*cli, "applied", "1"]) == 0
    assert main([*cli, "show", "1"]) == 0
    assert "Planned only, one.pdf, letter.docx" in capsys.readouterr().out
