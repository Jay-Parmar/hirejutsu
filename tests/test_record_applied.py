"""Record a submission from a job link without fetching the page or claiming to have sent files."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Barrier

import pytest

from hirejutsu import store as storage
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands import track
from hirejutsu.followups import open_followups
from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
URL = "https://careers.example.org/jobs?id=42"
LEVER = "https://jobs.lever.co/acme/42"
ASHBY = "https://jobs.ashbyhq.com/Acme%20Co/01234567-1234-1234-1234-123456789012"


def record(home, url=URL, *, title="Engineer", company="Acme", note=None):
    args = ["--home", str(home), "record-applied", "--title", title, "--company", company, "--url", url]
    if note is not None:
        args.extend(["--note", note])
    return main(args)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "hirejutsu.db") as store:
        yield store


def test_record_once_without_opening_the_link(tmp_path, store, monkeypatch, capsys):
    monkeypatch.setattr(track, "open_url", lambda url: pytest.fail("opened a browser"))
    monkeypatch.setattr(App, "client", property(lambda app: pytest.fail("requested an HTTP client")))
    assert record(tmp_path, title=" Engineer ", company=" Acme ", note="Referral") == 0
    [job] = store.find_jobs()
    assert (job.source, job.title, job.company, job.url, job.status) == ("manual", "Engineer", "Acme", URL, "applied")
    assert store.applications() == [("Acme", job.status_at, False)]
    assert record(tmp_path, note="Must not replace the original note") == 0
    assert "Left status applied unchanged" in capsys.readouterr().out
    assert store.find_jobs() == [job]
    assert store.history(job.id) == [("applied", job.status_at, "Referral")]
    [receipt] = store.receipts(job.id)
    assert receipt["url"] == URL and receipt["channel"] == "manual"
    assert not receipt["confirmed"] and not receipt["attachments"]


def test_backfill_starts_a_followup_even_when_the_job_was_saved_later(tmp_path, store):
    store.upsert_jobs([Job("lever", "a", "Engineer", "Acme", LEVER)], datetime.now(timezone.utc))
    store.set_status(1, "saved")
    day = date.today() - timedelta(days=10)
    args = ["--home", str(tmp_path), "record-applied", "--company", "Acme", "--title", "Engineer",
            "--url", LEVER, "--date", day.isoformat(), "--channel", "referral"]
    assert main(args) == 0
    assert record(tmp_path, LEVER) == 0
    [receipt] = store.receipts(1)
    assert receipt["at"].astimezone().date() == day
    assert receipt["channel"] == "referral" and not receipt["confirmed"]
    assert store.get_job(1).first_seen > receipt["at"] == store.get_job(1).status_at
    assert store.applications() == [("Acme", receipt["at"], False)]
    [followup] = open_followups(store.histories()[1], 5)
    assert followup.at == receipt["at"]
    store.set_status(1, "interview")
    assert store.applications() == [("Acme", receipt["at"], True)]


@pytest.mark.parametrize("day", ["2026-02-30", "20250101", "2025-W02-1", "9999-12-31", "0000-01-01"])
def test_invalid_submission_date_leaves_history_empty(tmp_path, store, day):
    assert main(["--home", str(tmp_path), "record-applied", "--company", "Acme", "--title", "Engineer",
                 "--url", URL, "--date", day]) == 2
    assert not store.find_jobs()


def test_preserve_distinct_postings_with_the_same_title_and_company(tmp_path, store):
    other = "https://careers.example.org/jobs?id=43"
    assert record(tmp_path) == record(tmp_path, other) == 0
    assert [job.url for job in store.find_jobs()] == [URL, other]


@pytest.mark.parametrize(("saved", "link"), [
    (URL, URL),
    (LEVER, LEVER + "/apply?src=board"),
    ("https://boards.greenhouse.io/acme/jobs/42", "https://job-boards.greenhouse.io/acme/jobs/42?ref=friend"),
    (ASHBY, ASHBY + "/application?src=board"),
])
def test_reuse_a_saved_job_without_refreshing_it(store, tmp_path, saved, link):
    store.upsert_jobs([Job("board", "a", "Engineer", "Acme", saved, description="Full posting")], NOW)
    store.set_status(1, "saved", "Follow up with Sam", at=NOW)
    assert record(tmp_path, link) == 0
    [job] = store.find_jobs()
    assert (job.key, job.status, job.url, job.last_seen) == ("board:a", "applied", saved, NOW)
    assert job.description == "Full posting" and job.note == "Follow up with Sam"
    assert [status for status, _, _ in store.history(1)] == ["saved", "applied"]
    assert len(store.receipts(1)) == 1


def test_only_parse_candidate_links_and_check_the_entire_destination(store, tmp_path, monkeypatch):
    links = [LEVER + "0", "https://jobs.eu.lever.co/acme/42", URL, LEVER]
    links.extend(f"https://jobs.lever.co/other/{i}" for i in range(100))
    store.upsert_jobs([Job("board", str(i), "Engineer", "Acme", url) for i, url in enumerate(links)], NOW)
    original = storage.target_for

    def checked(link):
        assert "/other/" not in link
        return original(link)

    monkeypatch.setattr(storage, "target_for", checked)
    assert record(tmp_path, LEVER + "/apply") == 0
    assert record(tmp_path, URL) == 0
    assert set(store.histories()) == {3, 4}


@pytest.mark.parametrize("status", ["interview", "offer", "rejected", "new", "saved", "skipped"])
def test_an_alias_cannot_restart_an_earlier_attempt(store, tmp_path, status):
    store.upsert_jobs([Job("lever", "a", "Engineer", "Acme", LEVER)], NOW)
    store.set_status(1, "applied", at=NOW)
    store.set_status(1, status, "Keep this", at=NOW)
    # A new copy on another board should not mask the first receipt when the original link changes.
    store.upsert_jobs([Job("lever", "a", "Updated", "Acme", URL),
                       Job("board", "b", "Engineer", "Acme", LEVER)], NOW)
    original = store.find_jobs(), store.histories(), store.receipts(1)
    assert record(tmp_path, LEVER + "/apply", note="Duplicate") == 0
    assert (store.find_jobs(), store.histories(), store.receipts(1)) == original


def test_leave_an_outcome_alone_even_without_an_application_receipt(store, tmp_path):
    store.upsert_jobs([Job("board", "a", "Engineer", "Acme", URL)], NOW)
    store.set_status(1, "rejected", "Position filled", at=NOW)
    assert record(tmp_path) == 0
    assert store.history(1) == [("rejected", NOW, "Position filled")]
    assert store.receipts(1) == []


def test_a_plan_for_the_same_destination_rolls_back_the_new_job(store, tmp_path):
    job = Job("board", "a", "Engineer", "Acme", URL)
    store.upsert_jobs([job], NOW)
    store.prepare_application(1, {"job_key": job.key, "url": LEVER + "/apply"})
    assert record(tmp_path, LEVER) == 2
    assert [saved.key for saved in store.find_jobs()] == [job.key]
    assert store.histories() == {}


def test_do_not_guess_between_matching_jobs(store, tmp_path, capsys):
    store.upsert_jobs([Job(source, "a", "Engineer", "Acme", LEVER) for source in ("lever", "board")], NOW)
    assert record(tmp_path, LEVER + "/apply") == 2
    assert "Several jobs match the link (1, 2)" in capsys.readouterr().out
    assert store.histories() == {}


def test_do_not_guess_if_a_link_is_shared_or_skipped(store, tmp_path):
    store.upsert_jobs([Job("board", "a", "Engineer", "Acme", URL)], NOW)
    assert record(tmp_path, title="Designer") == 2
    assert store.histories() == {}
    store.set_status(1, "skipped", at=NOW)
    assert record(tmp_path) == 2
    assert store.history(1) == [("skipped", NOW, "")]


def test_shared_link_with_different_title_is_not_reported_as_a_duplicate(store, tmp_path, capsys):
    assert record(tmp_path) == 0
    history = store.history(1)
    assert record(tmp_path, title="Designer") == 2
    assert "title or company differs" in capsys.readouterr().out
    assert store.history(1) == history and len(store.receipts(1)) == 1


@pytest.mark.parametrize(("title", "company"), [("Designer", "Acme"), ("Engineer", "Other"),
                                              ("Engineer", "Acme UK")])
def test_a_verified_alias_cannot_silently_change_the_employer_or_role(store, tmp_path, title, company, capsys):
    store.upsert_jobs([Job("lever", "a", "Engineer", "Acme", LEVER)], NOW)
    assert record(tmp_path, LEVER + "/apply", title=title, company=company) == 2
    assert "title or company differs" in capsys.readouterr().out
    assert store.get_job(1).status == "new"
    assert store.history(1) == store.receipts(1) == []


def test_different_non_latin_companies_are_not_considered_equal(store, tmp_path):
    store.upsert_jobs([Job("lever", "a", "Engineer", "\u4eac", LEVER)], NOW)
    assert record(tmp_path, LEVER + "/apply", company="\u5ddd") == 2
    assert store.history(1) == []


def test_an_existing_plan_is_never_confirmed_by_link(store, tmp_path):
    job = Job("lever", "a", "Engineer", "Acme", LEVER)
    store.upsert_jobs([job], NOW)
    plan = {"job_key": job.key, "url": LEVER + "/apply", "resume": {"path": "cv.pdf", "sha256": "a" * 64}}
    store.prepare_application(1, plan)
    assert store.claim_application(1, plan)
    assert record(tmp_path, LEVER) == 2
    assert store.history(1) == []
    store.finish_application(1, {"status": "ready_for_review"})
    store.release_application(1)
    assert record(tmp_path, LEVER) == 0
    [receipt] = store.receipts(1)
    assert not receipt["confirmed"] and receipt["attachments"]["resume"]["name"] == "cv.pdf"


@pytest.mark.parametrize("url", [
    "file:///private", "javascript:private", "https://me:private@example.org/jobs", "https://[",
    "https://example.org:private/jobs", "https://example.org:/jobs", "https://example.org\\private",
    "https://example.org/jobs?token=private", "https://example.org/jobs?%73ession=private",
    "https://127.0.0.1/secret", "https://example.org/\nprivate", "https://example.org/" + "x" * 2048,
])
def test_bad_links_are_rejected_without_echoing_them(store, tmp_path, capsys, url):
    assert record(tmp_path, url) == 2
    assert url not in capsys.readouterr().out
    assert not store.find_jobs()


@pytest.mark.parametrize(("title", "company"), [("", "Acme"), ("Engineer", "  "), ("One\nTwo", "Acme")])
def test_require_a_title_and_company(store, tmp_path, title, company):
    assert record(tmp_path, title=title, company=company) == 2
    assert not store.find_jobs()


def test_two_commands_record_one_attempt(store, tmp_path):
    barrier = Barrier(2, timeout=10)

    def record_once(job):
        with Store(tmp_path / "hirejutsu.db") as other:
            barrier.wait()
            return other.record_application(job)[1]

    aliases = [Job("manual", str(i), "Engineer", "Acme", url) for i, url in enumerate([LEVER, LEVER + "/apply"])]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(record_once, aliases)) == [False, True]
    assert len(store.find_jobs()) == len(store.receipts(1)) == 1
