import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
import requests
from fakes import FakeClient, board_config, fixture

from hirejutsu import sources
from hirejutsu.cli import main
from hirejutsu.companies import Company
from hirejutsu.config import Config
from hirejutsu.daily import candidates
from hirejutsu.models import Job
from hirejutsu.pipeline import fetch_all
from hirejutsu.sources import Source
from hirejutsu.sources.ashby import Ashby
from hirejutsu.sources.ats import AtsSource
from hirejutsu.sources.bamboohr import BambooHR
from hirejutsu.sources.breezy import Breezy
from hirejutsu.sources.greenhouse import Greenhouse
from hirejutsu.sources.lever import Lever
from hirejutsu.sources.personio import Personio
from hirejutsu.sources.recruitee import Recruitee
from hirejutsu.sources.smartrecruiters import SmartRecruiters
from hirejutsu.sources.teamtailor import Teamtailor
from hirejutsu.sources.workable import Workable
from hirejutsu.sources.workday import Workday
from hirejutsu.store import MIGRATIONS, Store

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)
TEAMTAILOR = "https://acme.teamtailor.com/jobs.rss"
ACME = Company("boards", "acme", "Acme")


class Boards(AtsSource):
    """An ATS that lists every open job, whose boards give the jobs in pages or fail with the error there."""

    name = "boards"
    complete = True

    def __init__(self, tmp_path, pages):
        super().__init__(Config({"search": {"keywords": ["engineer"]}}, tmp_path), FakeClient())
        self.pages = pages

    def boards(self):
        return list(self.pages)

    def board_jobs(self, board):
        found = self.pages[board]
        if isinstance(found, Exception):
            raise found
        return found


class Listed:
    """A source that read its boards in full, or failed with error."""

    name = "boards"
    warning = ""

    def __init__(self, jobs, listings, error=None):
        self.jobs = jobs
        self.listings = listings
        self.error = error

    def fetch(self):
        if self.error:
            raise self.error
        return self.jobs


class Replaced(Source):
    """A source whose one board, Acme's, now lists only job 9, which is not wanted."""

    name = "boards"

    def fetch(self):
        self.listings = {"Acme": {"boards:9"}}
        return []


def posting(number, title="Backend Engineer", company="Acme") -> Job:
    return Job("boards", str(number), title, company, f"https://ats.test/{number}",
               posted_at=datetime.now(timezone.utc) - timedelta(days=1))


def test_complete_sources_remember_every_listed_job(tmp_path):
    source = Boards(tmp_path, {ACME: [posting(1), posting(2, title="Chef")]})
    assert [job.key for job in source.fetch()] == ["boards:1"]
    assert source.listings == {"Acme": {"boards:1", "boards:2"}}


def test_boards_that_failed_are_left_out_with_their_name(tmp_path):
    pages = {
        ACME: [posting(1)],
        Company("boards", "beta", "Beta"): requests.ConnectionError("no network"),
        Company("boards", "beta-eu", "Beta"): [posting(2, company="Beta")],
    }
    source = Boards(tmp_path, pages)
    source.fetch()
    assert source.listings == {"Acme": {"boards:1"}}


def test_boards_that_list_no_jobs_are_left_out_with_their_name(tmp_path):
    pages = {
        ACME: [posting(1)],
        Company("boards", "beta", "Beta"): [],
        Company("boards", "beta-eu", "Beta"): [posting(2, company="Beta")],
        Company("boards", "gamma", "Gamma"): [],
    }
    source = Boards(tmp_path, pages)
    source.fetch()
    assert source.listings == {"Acme": {"boards:1"}}


def test_other_sources_remember_nothing(tmp_path):
    source = Boards(tmp_path, {ACME: [posting(1)]})
    source.complete = False
    source.fetch()
    assert source.listings is None


@pytest.mark.parametrize("cls", [Greenhouse, Lever, Ashby, Recruitee, Workable, Personio, Breezy, BambooHR, Teamtailor])
def test_boards_that_list_every_job_are_complete(cls):
    assert cls.complete


@pytest.mark.parametrize("cls", [Workday, SmartRecruiters])
def test_boards_read_only_in_part_are_not_complete(cls):
    assert not cls.complete


def test_jobs_the_title_filter_drops_are_still_remembered(tmp_path):
    config = board_config(tmp_path, "lever", {"zoox": "Zoox"}, search={"keywords": ["partner"], "max_age_days": 100000})
    source = Lever(config, FakeClient({"https://jobs.lever.co/v0/postings/zoox": fixture("lever.json")}))
    assert len(source.fetch()) == 1
    assert len(source.listings["Zoox"]) == 3


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def closed_dates(store) -> dict[str, datetime | None]:
    return {job.key: job.closed_at for job in store.find_jobs()}


def test_jobs_no_longer_listed_are_closed(store):
    other = Job("other", "1", "Backend Engineer", "Acme", "https://other.test/1")
    store.upsert_jobs([posting(1), posting(2), posting(3, company="Beta"), other], NOW - timedelta(days=1))
    closed = store.record_listings("boards", {"Acme": {"boards:1"}}, NOW)
    assert [job.key for job in closed] == ["boards:2"]
    assert closed[0].closed_at == NOW
    assert closed_dates(store) == {"boards:1": None, "boards:2": NOW, "boards:3": None, "other:1": None}


def test_jobs_still_listed_are_seen_again(store):
    store.upsert_jobs([posting(1), posting(2, company="Beta")], NOW - timedelta(days=5))
    store.record_listings("boards", {"Acme": {"boards:1", "boards:9"}}, NOW)
    last_seen = {job.key: job.last_seen for job in store.find_jobs()}
    assert last_seen == {"boards:1": NOW, "boards:2": NOW - timedelta(days=5)}


def test_a_job_is_closed_once(store):
    store.upsert_jobs([posting(1)], NOW - timedelta(days=2))
    store.record_listings("boards", {"Acme": set()}, NOW - timedelta(days=1))
    assert store.record_listings("boards", {"Acme": set()}, NOW) == []
    assert closed_dates(store) == {"boards:1": NOW - timedelta(days=1)}


def test_a_closed_job_listed_again_is_open(store):
    store.upsert_jobs([posting(1)], NOW - timedelta(days=2))
    store.record_listings("boards", {"Acme": set()}, NOW - timedelta(days=1))
    assert store.record_listings("boards", {"Acme": {"boards:1"}}, NOW) == []
    assert closed_dates(store) == {"boards:1": None}


def test_tracked_jobs_note_that_their_posting_closed(store):
    store.upsert_jobs([posting(n) for n in (1, 2, 3, 4)], NOW - timedelta(days=3))
    ids = {job.external_id: job.id for job in store.find_jobs()}
    store.set_status(ids["1"], "applied", note="via referral", at=NOW - timedelta(days=2))
    store.set_status(ids["2"], "skipped", at=NOW - timedelta(days=2))
    store.set_status(ids["3"], "interview", at=NOW - timedelta(days=2))
    store.record_listings("boards", {"Acme": set()}, NOW)
    applied = store.get_job(ids["1"])
    assert (applied.status, applied.note) == ("applied", "via referral")
    assert store.history(ids["1"])[-1] == (None, NOW, "Posting closed")
    assert store.history(ids["3"])[-1] == (None, NOW, "Posting closed")
    assert [note for _, _, note in store.history(ids["2"])] == [""]
    assert store.history(ids["4"]) == []


def test_tracked_jobs_note_that_their_posting_is_back(store):
    store.upsert_jobs([posting(n) for n in (1, 2, 3)], NOW - timedelta(days=3))
    ids = {job.external_id: job.id for job in store.find_jobs()}
    store.set_status(ids["1"], "saved", at=NOW - timedelta(days=3))
    store.set_status(ids["3"], "applied", at=NOW - timedelta(days=3))
    store.record_listings("boards", {"Acme": {"boards:3", "boards:9"}}, NOW - timedelta(days=1))
    store.record_listings("boards", {"Acme": {"boards:1", "boards:2", "boards:3"}}, NOW)
    assert store.history(ids["1"])[-2:] == [
        (None, NOW - timedelta(days=1), "Posting closed"),
        (None, NOW, "Posting reopened"),
    ]
    assert store.history(ids["2"]) == []
    assert [note for _, _, note in store.history(ids["3"])] == [""]


def test_a_fetch_closes_jobs_its_boards_no_longer_list(store):
    store.upsert_jobs([posting(1), posting(2)], NOW - timedelta(days=1))
    [result] = fetch_all([Listed([posting(3)], {"Acme": {"boards:1", "boards:3"}})], store, now=NOW)
    assert [job.key for job in result.closed] == ["boards:2"]
    assert closed_dates(store) == {"boards:1": None, "boards:2": NOW, "boards:3": None}


def test_a_failed_fetch_closes_nothing(store):
    store.upsert_jobs([posting(1)], NOW - timedelta(days=1))
    [result] = fetch_all([Listed([], {"Acme": set()}, error=RuntimeError("boom"))], store, now=NOW)
    assert result.closed == []
    assert closed_dates(store) == {"boards:1": None}


def test_closed_jobs_are_never_picked(store):
    store.upsert_jobs([posting(1), posting(2)], NOW - timedelta(hours=1))
    store.record_listings("boards", {"Acme": {"boards:1"}}, NOW)
    assert [job.key for job in candidates(store, NOW)] == ["boards:1"]


@pytest.fixture
def replaced(tmp_path, monkeypatch):
    """A data folder with a job applied to 12 days ago and a new one, both gone from their board."""
    monkeypatch.setattr(sources, "SOURCES", {"boards": Replaced})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([posting(1), posting(2, title="Data Engineer")], now - timedelta(days=20))
        store.set_status(1, "applied", at=now - timedelta(days=12))
    return tmp_path


def test_fetch_names_tracked_jobs_that_were_taken_down(replaced, capsys):
    assert main(["--home", str(replaced), "fetch"]) == 0
    out = capsys.readouterr().out
    assert "Taken down: Backend Engineer at Acme (applied 12 days ago)" in out
    assert "Data Engineer" not in out


def test_show_gives_the_date_a_posting_was_taken_down(replaced, capsys):
    main(["--home", str(replaced), "fetch"])
    capsys.readouterr()
    assert main(["--home", str(replaced), "show", "1"]) == 0
    out = capsys.readouterr().out
    closed = next(line for line in out.splitlines() if line.startswith("Closed"))
    assert datetime.now().astimezone().strftime("%Y-%m-%d") in closed
    assert "Posting closed" in out


def test_older_database_gets_closed_at(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[0])
    conn.execute("PRAGMA user_version = 1")
    conn.close()
    with Store(path) as store:
        store.upsert_jobs([posting(1)], NOW)
        assert store.find_jobs()[0].closed_at is None


def feed(numbers) -> str:
    """A Teamtailor feed listing these job numbers."""
    items = "".join(f"<item><title>Job {n}</title><guid>job-{n}</guid><link>https://acme.test/{n}</link></item>"
                    for n in numbers)
    return f"<rss><channel><title>Acme</title>{items}</channel></rss>"


def test_teamtailor_reads_every_page_of_a_big_board(tmp_path):
    def page(params):
        return feed(range(params["offset"], min(params["offset"] + params["per_page"], 230)))

    client = FakeClient({TEAMTAILOR: page})
    source = Teamtailor(board_config(tmp_path, "teamtailor", {"acme": "Acme"}), client)
    jobs = source.board_jobs(Company("teamtailor", "acme", "Acme"))
    assert len({job.external_id for job in jobs}) == 230
    assert [call[2]["offset"] for call in client.calls] == [0, 100, 200]


def test_teamtailor_stops_when_a_feed_ignores_the_offset(tmp_path):
    def same_page(params):
        if params["offset"] > 1000:
            raise RuntimeError("read the same page over and over")
        return feed(range(100))

    client = FakeClient({TEAMTAILOR: same_page})
    source = Teamtailor(board_config(tmp_path, "teamtailor", {"acme": "Acme"}), client)
    jobs = source.board_jobs(Company("teamtailor", "acme", "Acme"))
    assert len(jobs) == 100
    assert [call[2]["offset"] for call in client.calls] == [0, 100]
