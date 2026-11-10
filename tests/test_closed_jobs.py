from fakes import FakeClient, board_config

from hirejutsu.companies import Company
from hirejutsu.sources.teamtailor import Teamtailor

TEAMTAILOR = "https://acme.teamtailor.com/jobs.rss"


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
