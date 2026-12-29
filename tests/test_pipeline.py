import logging
from datetime import datetime, timedelta, timezone

import pytest
from fakes import FakeClient

from hirejutsu.config import Config
from hirejutsu.models import Job
from hirejutsu.pipeline import fetch_all
from hirejutsu.sources import boards
from hirejutsu.store import Store

NOW = datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc)


class StaticSource:
    def __init__(self, name, jobs=None, error=None, warning=""):
        self.name = name
        self.jobs = jobs or []
        self.error = error
        self.warning = warning

    def fetch(self):
        if self.error:
            raise self.error
        return self.jobs


def job(source, external_id, **kwargs):
    fields = {"title": "Engineer", "company": "Acme", "url": f"https://jobs.example/{external_id}"}
    fields.update(kwargs)
    return Job(source=source, external_id=external_id, **fields)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as store:
        yield store


def test_fetch_all_saves_jobs(store):
    results = fetch_all([StaticSource("a", [job("a", "1"), job("a", "2")])], store, now=NOW)
    assert [(r.source, r.found, r.added, r.error) for r in results] == [("a", 2, 2, "")]
    assert len(store.find_jobs()) == 2


def test_fetch_all_counts_only_new_jobs(store):
    fetch_all([StaticSource("a", [job("a", "1")])], store, now=NOW)
    results = fetch_all([StaticSource("a", [job("a", "1"), job("a", "2")])], store, now=NOW)
    assert results[0].added == 1


def test_failing_source_does_not_stop_others(store):
    results = fetch_all(
        [StaticSource("bad", error=RuntimeError("boom")), StaticSource("good", [job("good", "1")])],
        store,
        now=NOW,
    )
    by_source = {result.source: result for result in results}
    assert by_source["bad"].error == "RuntimeError: boom"
    assert by_source["good"].added == 1


def test_fetch_all_logs_each_source(store):
    fetch_all([StaticSource("a", [job("a", "1")]), StaticSource("b", error=ValueError("x"))], store, now=NOW)
    rows = {row["source"]: (row["found"], row["error"]) for row in store.last_fetches()}
    assert rows == {"a": (1, ""), "b": (0, "ValueError: x")}


def test_partial_failure_is_kept_as_warning(store):
    results = fetch_all([StaticSource("a", [job("a", "1")], warning="1 of 2 boards failed")], store, now=NOW)
    assert (results[0].added, results[0].error, results[0].warning) == (1, "", "1 of 2 boards failed")
    assert store.last_fetches()[0]["error"] == "1 of 2 boards failed"


def test_refusals_keep_partial_jobs_and_hide_provider_instructions(store, caplog):
    caplog.set_level(logging.DEBUG, logger="hirejutsu.pipeline")
    raw = "response status code 429 (blocked: use a proxy) https://example.com/?token=secret"
    coverage = "1 of 3 searches completed without errors; 2 attempted. "
    failed, partial, empty = fetch_all([
        StaticSource("bad", error=RuntimeError(raw)),
        StaticSource("some", [job("some", "1")], warning=coverage + raw),
        StaticSource("empty"),
    ], store, now=NOW)
    assert "HTTP 429" in failed.error and "Wait" in failed.error
    assert partial.warning == coverage + failed.error
    assert partial.added == 1 and not partial.error
    assert empty.found == 0 and not empty.error and not empty.warning
    rows = {row["source"]: (row["outcome"], row["error"]) for row in store.last_fetches()}
    assert rows == {"bad": ("failed", failed.error), "some": ("partial", partial.warning), "empty": ("ok", "")}
    assert store.failed_sources() == ["bad"]
    for output in (caplog.text, failed.error, partial.warning):
        assert "proxy" not in output and "secret" not in output


def test_a_board_count_is_not_an_http_status(store):
    warning = "429 of 500 boards failed"
    result, = fetch_all([StaticSource("a", warning=warning)], store, now=NOW)
    assert result.warning == warning


@pytest.mark.parametrize("with_job", [True, False])
def test_board_warning_stops_searches_and_does_not_leak_to_logs(store, tmp_path, caplog, monkeypatch, with_job):
    caplog.set_level(logging.DEBUG)
    searches = []

    def scrape(**search):
        searches.append(search)
        logging.getLogger("JobSpy:Indeed").warning("response status code 429 (blocked: use a proxy)")
        return [{"id": "1", "title": "Engineer", "job_url": "https://jobs.example/1"}] if with_job else []

    monkeypatch.setattr(boards, "_scrape", scrape)
    config = Config({"search": {"keywords": ["python", "engineer"]}, "sources": {"indeed": {"delay_seconds": 0}}},
                    tmp_path)
    result, = fetch_all([boards.Indeed(config, FakeClient())], store, now=NOW)
    assert len(searches) == 1
    assert result.found == int(with_job)
    assert "429" in (result.warning if with_job else result.error)
    assert "proxy" not in caplog.text
    assert store.last_fetches()[0]["outcome"] == ("partial" if with_job else "failed")


def test_fetch_all_drops_duplicates_and_incomplete_jobs(store):
    jobs = [job("a", "1"), job("a", "1", title="Newer"), job("a", "2", title=" "), job("a", "3", url="")]
    results = fetch_all([StaticSource("a", jobs)], store, now=NOW)
    assert results[0].found == 1
    assert [stored.title for stored in store.find_jobs()] == ["Newer"]


@pytest.mark.parametrize(
    "source, original, new",
    [
        ("lever", "https://jobs.lever.co/acme/12", "https://jobs.lever.co/acme/12/apply?src=news"),
        ("greenhouse", "https://boards.greenhouse.io/acme/jobs/12", "https://acme.example/careers/12"),
        ("manual", "https://jobs.lever.co/acme/12", "https://jobs.lever.co/beta/12"),
    ],
)
def test_updates_accept_aliases_custom_pages_and_manual_corrections(store, source, original, new):
    store.upsert_jobs([job(source, "12", url=original)], NOW)
    result, = fetch_all([StaticSource(source, [job(source, "12", url=new)])], store, now=NOW)
    assert (result.added, result.error, result.warning) == (0, "", "")
    assert store.get_job(1).url == new


def test_collisions_do_not_prevent_unrelated_closures(store):
    first = job("lever", "12", url="https://jobs.lever.co/acme/12")
    gone = job("lever", "14", url="https://jobs.lever.co/acme/14")
    store.upsert_jobs([first, gone], NOW)
    source = StaticSource("lever", [
        job("lever", "12", company="Beta", url="https://jobs.eu.lever.co/beta/12"),
        job("lever", "15", url="https://jobs.lever.co/acme/15"),
    ], warning="1 board failed.")
    source.listings = {"Beta": {"lever:12"}, "Acme": {"lever:15"}}
    result, = fetch_all([source], store, now=NOW + timedelta(days=1))
    assert "1 board failed." in result.warning and "conflicting" in result.warning
    assert [item.key for item in result.closed] == ["lever:14"]
    assert store.get_job(1).closed_at is None
    assert store.get_job(1).last_seen == NOW


def test_slow_fetch_cannot_overwrite_newer_results_or_close_a_saved_job(store, tmp_path):
    newer = NOW + timedelta(minutes=2)
    source = StaticSource("a", [job("a", "1", title="Updated"), job("a", "2")])
    fetch_all([source], store, now=newer)
    store.set_status(2, "saved", at=newer)
    older = StaticSource("a", [job("a", "1"), job("a", "3")])
    older.listings = {"Acme": {"a:1", "a:3"}}
    with Store(tmp_path / "test.db") as other:
        result, separate = fetch_all([older, StaticSource("b", [job("b", "4")])], other, now=NOW)
    assert "newer" in result.error
    assert (result.added, result.closed, separate.added) == (0, [], 1)
    assert store.get_job(1).title == "Updated"
    assert store.get_job(1).last_seen == newer
    assert store.get_job(2).closed_at is None
    assert len(store.history(2)) == 1
    assert store.last_fetches()[0]["started_at"] == newer.isoformat()


def test_fetch_log_failure_rolls_back_jobs_closures_and_history(store, monkeypatch):
    store.upsert_jobs([job("a", "1")], NOW)
    store.set_status(1, "saved", at=NOW)
    source = StaticSource("a", [job("a", "2")])
    source.listings = {"Acme": {"a:2"}}

    def no_space(*args):
        raise OSError("disk full")

    monkeypatch.setattr(store, "log_fetch", no_space)
    with pytest.raises(OSError, match="disk full"):
        fetch_all([source], store, now=NOW + timedelta(minutes=5))
    assert store.get_job(2) is None
    assert store.get_job(1).closed_at is None
    assert len(store.history(1)) == 1
    assert store.last_fetches() == []
