"""Manual links share history without enabling browser fill."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from fakes import fixture
from hirejutsu.agent_jobs import details
from hirejutsu.app import App
from hirejutsu.daily import candidates
from hirejutsu.destinations import manual_destination, posting_for, target_for
from hirejutsu.models import Job
from hirejutsu.store import Store

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
SMART = "https://jobs.smartrecruiters.com/ServiceNow/744000156093019"
WORKABLE = "https://apply.workable.com/huggingface/j/81B46579FE/"
RECRUITEE = "https://channable.recruitee.com/o/talent-acquisition-partner"
POSTINGS = [
    ("smartrecruiters", SMART, SMART + "-principal-engineer?oga=true"),
    ("workable", WORKABLE, WORKABLE + "apply/?utm_source=board"),
    ("recruitee", RECRUITEE, RECRUITEE + "/c/new?utm_medium=email&utm_campaign=jobs"),
]


@pytest.mark.parametrize("portal, url, alias", POSTINGS)
def test_job_lookup_marks_a_manual_handoff_without_disclosing_the_url(tmp_path, portal, url, alias):
    app = App(tmp_path)
    with app.store as store:
        store.upsert_jobs([Job(portal, "role", "Engineer", "Acme", alias)], NOW)
        args = SimpleNamespace(id=1, url=False, offset=None, description=False, fit=False)
        result = details(app, args)
        assert result["manual"] == portal and "portal" not in result and "url" not in result


def test_smartrecruiters_listing_and_apply_link_identify_the_same_vacancy():
    detail = fixture("smartrecruiters_posting.json")
    assert manual_destination(detail["postingUrl"]) == manual_destination(detail["applyUrl"]) == (
        "smartrecruiters", SMART,
    )


@pytest.mark.parametrize("portal, url, alias", POSTINGS)
def test_tracking_aliases_never_become_fill_targets(portal, url, alias):
    for link in (url, url.rstrip("/"), alias, alias.split("?")[0].rstrip("/") + "/"):
        assert manual_destination(link) == posting_for(link) == (portal, url)
        assert target_for(link) is None


@pytest.mark.parametrize("portal, url, alias", POSTINGS)
def test_aliases_match_in_the_queue_and_receipts_after_a_link_changes(tmp_path, portal, url, alias):
    with Store(tmp_path / "jobs.db") as store:
        board = Job("board", "copy", "Engineer", "Acme", alias)
        original = Job(portal, "id", "Engineer", "Acme", url.rstrip("/"))
        store.upsert_jobs([board, original], NOW)
        assert [job.id for job in candidates(store, NOW)] == [2]
        assert [job.id for job in store.application_matches(alias)] == [1, 2]
        store.set_status(2, "applied", at=NOW)
        original.url = "https://careers.example.org/changed"
        store.upsert_jobs([original], NOW)
        assert [job.id for job in store.application_matches(url)] == [1, 2]
        assert board.posting_key in store.outreach_exclusions("Emailed ")
        assert store.application_conflict(1, alias)
        assert not store.record_application(board)[1]
        assert len(store.receipts(2)) == 1


@pytest.mark.parametrize("url, other", [
    (SMART, SMART.replace("ServiceNow", "Other")),
    (SMART, SMART + "0-engineer"),
    (WORKABLE, WORKABLE.replace("huggingface", "other")),
    (WORKABLE, WORKABLE.replace("81B", "81b")),
    (RECRUITEE, RECRUITEE.replace("channable", "other")),
    (RECRUITEE, RECRUITEE + "-2"),
])
def test_manual_postings_stay_scoped_to_the_board_and_role(tmp_path, url, other):
    assert manual_destination(url) != manual_destination(other)
    with Store(tmp_path / "jobs.db") as store:
        links = (url, other, url + "?jobId=42", url + "?jobId=43")
        store.upsert_jobs([Job("board", str(i), "Engineer", "Acme", link) for i, link in enumerate(links)], NOW)
        assert [job.id for job in store.application_matches(url)] == [1]
        assert [job.id for job in store.application_matches(url + "?jobId=43")] == [4]
        assert len(candidates(store, NOW)) == 4


@pytest.mark.parametrize("url", [
    SMART + "-title/apply", SMART + "-bad%2Fpath", SMART + "?oga=42", SMART + "?oga=true&jid=3",
    SMART.replace("jobs.", "careers."), SMART.replace("ServiceNow/", ""), SMART.replace("/744", "/id-744"),
    WORKABLE.replace("huggingface/", ""), WORKABLE + "apply/extra", WORKABLE + "?oga=true",
    WORKABLE.replace("huggingface", ".."), WORKABLE.replace("81B", "%2f"), WORKABLE.replace("https", "http"),
    RECRUITEE + "/c", RECRUITEE + "/c/new/42", RECRUITEE.replace("channable.", ""),
    RECRUITEE.replace("channable", "www"), RECRUITEE.replace("channable", "two.parts"),
    RECRUITEE.replace("channable.recruitee.com", "jobs.example.org"),
])
def test_unrecognized_paths_and_hosts_do_not_get_manual_destinations(url):
    assert manual_destination(url) is None


@pytest.mark.parametrize("url", [SMART, WORKABLE, RECRUITEE])
def test_ambiguous_links_are_not_merged_with_a_known_posting(url):
    for other in (
        url.replace("://", "://user@"), url.replace(".com/", ".com.example.org/"),
        url.replace(".com/", ".com:443/"), url.replace("https:", "http:"), url + "#job42",
        url + "?jobId=42", url + "?utm_source=board&id=7", url + "?utm_id=9",
        url + "?utm_source=board;jobId=42", url + "?utm_source=board%26id=9", url + "\\other",
    ):
        assert manual_destination(other) is None
        assert posting_for(other) != posting_for(url)
