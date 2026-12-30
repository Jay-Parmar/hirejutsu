"""Compact job queries against a temporary database."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store


@pytest.fixture
def home(tmp_path):
    now = datetime.now(timezone.utc)
    jobs = [Job("lever", str(i), f"Engineer {i}", "Acme", f"https://jobs.lever.co/acme/{i}",
                description="Private description", remote=True) for i in range(1, 8)]
    jobs[0].location = "Zürich"
    jobs[0].description = "Requirements:\nPython and Kubernetes\nNice to have:\nRust"
    jobs[1].description = "雪" * 800 + "last"
    jobs[2].title = "Long" * 1000
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, now)
        store.set_status(1, "saved", "Private note")
        store.record_listings("lever", {"Acme": {job.key for job in jobs[:-1]}}, now)
        store.record_picks(date.today(), [
            Match(store.get_job(i), 0.834, ["Private reason"]) for i in range(1, 8)
        ])
    return tmp_path


def run(home, capsys, *args, code=0):
    assert main(["--home", str(home), "agent", *args]) == code
    captured = capsys.readouterr()
    assert not captured.err
    assert "Private" not in captured.out
    return json.loads(captured.out)


def test_text_id_and_status_search(home, capsys):
    first = run(home, capsys, "search", "ZÜRICH acme", "--status", "saved")
    assert first == run(home, capsys, "search", "#1")
    assert first == {"jobs": [{"id": 1, "title": "Engineer 1", "company": "Acme", "place": "Zürich",
                               "status": "saved", "portal": "lever", "remote": True}]}
    assert run(home, capsys, "search", "#1", "--status", "new") == {"jobs": []}
    assert run(home, capsys, "search", "remote", "--ids", "--page", "2") == {"ids": [2]}


@pytest.mark.parametrize("command,order", [("search", [7, 6, 5, 4, 3, 2, 1]), ("today", [1, 2, 3, 4, 5, 6, 7])])
def test_lists_are_paged_and_ids_keep_the_same_order(home, capsys, command, order):
    first = run(home, capsys, command)
    assert first["next"] == 2
    assert run(home, capsys, command, "--ids") == {"ids": order[:5], "next": 2}
    assert run(home, capsys, command, "--ids", "--page", "2") == {"ids": order[5:]}
    assert run(home, capsys, command, "--page", "3") == {"jobs": []}
    last = run(home, capsys, command, "--page", "2")
    assert "next" not in last
    rows = first["jobs"] + last["jobs"]
    assert [row["id"] for row in rows] == order
    assert all(len(row["title"]) <= 72 for row in rows)
    assert all("url" not in row and "description" not in row and "note" not in row for row in rows)
    closed = next(row for row in rows if row["id"] == 7)
    assert closed["closed"] and "portal" not in closed
    if command == "today":
        assert first["jobs"][0]["score"] == 0.83


def test_search_windows_distinguish_posting_from_discovery(home, capsys):
    now = datetime.now(timezone.utc)
    with Store(home / "hirejutsu.db") as store:
        for number, hours in [(1, 1), (2, 3), (3, 25), (4, 170), (5, -1), (6, 2), (7, 4)]:
            job = store.get_job(number)
            job.posted_at = now - timedelta(hours=hours)
            job.remote = None if number == 6 else True
            store.upsert_jobs([job], now)
        store.record_listings("lever", {"Acme": {job.key for job in store.find_jobs()[:-1]}}, now)
    args = ("search", "--ids", "--remote", "--open", "--age")
    assert run(home, capsys, *args, "posted24") == {"ids": [1, 2]}
    assert run(home, capsys, *args, "posted7", "--status", "new") == {"ids": [2, 3]}
    assert run(home, capsys, *args, "seen24") == {"ids": [5, 4, 3, 2, 1]}
    assert run(home, capsys, *args, "posted7", "#7") == {"ids": []}


@pytest.mark.parametrize("filters, order", [
    ([], [7, 6, 5, 4, 3, 2, 1]),
    (["--age", "posted24"], [2, 5, 3, 1, 7, 4, 6]),
])
def test_search_can_save_a_page_then_continue_without_skipping_matches(tmp_path, capsys, filters, order):
    now = datetime.now(timezone.utc)
    jobs = [Job("test", str(i), "Engineer", "Acme", f"https://test/{i}",
                posted_at=now - timedelta(microseconds=us))
            for i, us in enumerate([2, 0, 1, 3, 1, 4, 3], 1)]
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs(jobs, now)
    args = ("search", "Engineer", "--status", "new", "--ids", *filters, "--after")
    first = run(tmp_path, capsys, *args, "0")
    assert first["ids"] == order[:5]
    assert "next" not in first
    with Store(tmp_path / "hirejutsu.db") as store:
        for number in first["ids"]:
            store.set_status(number, "saved")
        later = datetime.now(timezone.utc)
        store.upsert_jobs([Job("test", "8", "Engineer", "Acme", "https://test/8", posted_at=later)], later)
    assert run(tmp_path, capsys, *args, first["next_after"]) == {"ids": order[5:]}


@pytest.mark.parametrize("args", [
    ["--after", "bad"], ["--after", "20260101121212000000.0"], ["--after", "0", "--page", "2"],
])
def test_bad_search_cursor_is_rejected(home, capsys, args):
    with pytest.raises(SystemExit) as error:
        main(["--home", str(home), "agent", "search", *args])
    assert error.value.code == 2
    assert "after" in capsys.readouterr().err


def test_only_requested_fields_are_returned(home, capsys):
    data = run(home, capsys, "job", "1")
    assert data["source"] == "lever"
    assert not {"url", "fit", "description", "note"}.intersection(data)
    full = run(home, capsys, "job", "1", "--description", "--url")
    assert full["url"] == "https://jobs.lever.co/acme/1"
    assert full["description"] == "Requirements: Python and Kubernetes Nice to have: Rust"
    assert "next_offset" not in full


def test_description_offsets_count_characters(home, capsys):
    first = run(home, capsys, "job", "2", "--description")
    assert first["description"] == "雪" * 800
    last = run(home, capsys, "job", "2", "--description", "--offset", str(first["next_offset"]))
    assert last == {"id": 2, "description": "last"}


def test_fit_returns_skill_gaps_without_resume_text(home, capsys):
    (home / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (home / "resume.txt").write_text("Private developer\nBackend engineer\nBuilt tools with Python", encoding="utf-8")
    fit = run(home, capsys, "job", "1", "--fit")["fit"]
    assert fit["matched"] == 1
    assert fit["missing"] == ["Kubernetes"]
    assert fit["optional"] == ["Rust"]
    assert 0 <= fit["score"] <= 1


@pytest.mark.parametrize("args,error", [
    (["job", "99"], "unknown_job"),
    (["job", "1", "--fit"], "resume_unavailable"),
    (["job", "1", "--offset", "2"], "invalid_offset"),
    (["job", "1", "--description", "--offset", "-1"], "invalid_offset"),
    (["search", "x" * 257], "query_too_long"),
])
def test_job_lookup_errors_are_short(home, capsys, args, error):
    assert run(home, capsys, *args, code=1) == {"error": error}


@pytest.mark.parametrize("url", ["javascript:void(0)", "https://Private:password@example.com/title", "https://["])
def test_bad_urls_are_not_echoed(home, capsys, url):
    with Store(home / "hirejutsu.db") as store:
        job = store.get_job(1)
        job.url = url
        store.upsert_jobs([job], datetime.now(timezone.utc))
    assert run(home, capsys, "job", "1", "--url", code=1) == {"error": "invalid_url"}
