from datetime import datetime, timedelta, timezone

import requests
from fakes import FakeClient, board_config

from hirejutsu.companies import Company
from hirejutsu.config import Config
from hirejutsu.models import Job
from hirejutsu.sources.ats import AtsSource
from hirejutsu.sources.teamtailor import Teamtailor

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


def test_other_sources_remember_nothing(tmp_path):
    source = Boards(tmp_path, {ACME: [posting(1)]})
    source.complete = False
    source.fetch()
    assert source.listings is None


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
