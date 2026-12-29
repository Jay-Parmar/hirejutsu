"""JobSpy 1.3 and 1.4 diagnostics, without the optional dependency or network access."""

import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fakes import FakeClient

from hirejutsu.config import Config
from hirejutsu.pipeline import fetch_all
from hirejutsu.sources import boards
from hirejutsu.store import Store

ROW = {"id": "1", "title": "Engineer", "job_url": "https://jobs.example/1"}
REFUSAL = "response status code 429 (blocked: use a proxy) https://example.org/?token=secret"


class Frame:
    def __init__(self, rows=(), **attrs):
        self.rows = rows
        self.attrs = attrs

    def to_dict(self, orient):
        assert orient == "records"
        return list(self.rows)


@pytest.fixture
def scrape(monkeypatch):
    fake = Mock()
    monkeypatch.setitem(sys.modules, "jobspy", SimpleNamespace(scrape_jobs=fake))
    return fake


def source(tmp_path, cls=boards.Indeed):
    data = {"search": {"keywords": ["python", "backend"]}, "profile": {"locations": ["Pune"]},
            "sources": {cls.name: {"delay_seconds": 0}}}
    return cls(Config(data, tmp_path), FakeClient())


@pytest.mark.parametrize("attrs", [
    {"errors": {"indeed": REFUSAL}},
    {"warnings": {"indeed": [REFUSAL]}},
    {"warnings": {"indeed": ["Too many requests"]}},
])
def test_a_metadata_only_refusal_fails_and_stops_searching(tmp_path, scrape, attrs):
    scrape.return_value = Frame(**attrs)
    with Store(tmp_path / "test.db") as store:
        result, = fetch_all([source(tmp_path)], store)
        assert store.failed_sources() == ["indeed"]
    assert scrape.call_count == 1
    assert "Rate limited" in result.error and not result.warning
    assert "secret" not in result.error and "proxy" not in result.error


def test_duplicate_logs_and_metadata_keep_one_safe_warning_and_the_jobs(tmp_path, scrape, caplog):
    caplog.set_level(logging.DEBUG)

    def answer(**search):
        logging.getLogger("jobspy.ziprecruiter").error(REFUSAL)
        return Frame([ROW], errors={"zip_recruiter": REFUSAL})

    scrape.side_effect = answer
    board = source(tmp_path, boards.ZipRecruiter)
    with Store(tmp_path / "test.db") as store:
        result, = fetch_all([board], store)
        assert store.last_fetches()[0]["outcome"] == "partial"
        assert result.added == 1 and not result.error
    assert scrape.call_count == 1
    assert board.warning.count("HTTP 429") == 1
    assert "secret" not in caplog.text and "proxy" not in caplog.text


def test_a_filter_warning_in_metadata_does_not_cancel_the_next_search(tmp_path, scrape):
    scrape.side_effect = [Frame(warnings={"indeed": ["job_type isn't supported, ignoring it"]}), Frame([ROW])]
    board = source(tmp_path)
    assert len(board.fetch()) == 1
    assert "unsupported search filter" in board.warning
    assert scrape.call_count == 2


@pytest.mark.parametrize("logger_name", ["JobSpy:Indeed", "jobspy.indeed"])
def test_log_only_failure_is_caught_and_logger_restored(tmp_path, scrape, logger_name, monkeypatch):
    logger = logging.getLogger(logger_name)
    handlers = [logging.NullHandler()]
    monkeypatch.setattr(logger, "handlers", handlers)
    monkeypatch.setattr(logger, "propagate", True)
    monkeypatch.setattr(logger, "level", logging.CRITICAL)

    def answer(**search):
        logger.warning(REFUSAL)
        return Frame()

    scrape.side_effect = answer
    with Store(tmp_path / "test.db") as store:
        result, = fetch_all([source(tmp_path)], store)
    assert "HTTP 429" in result.error and scrape.call_count == 1
    assert logger.handlers is handlers and logger.propagate and logger.level == logging.CRITICAL


def test_real_empty_results_ignore_other_boards_and_the_end_of_pagination(tmp_path, scrape):
    def answer(**search):
        logging.getLogger("jobspy.linkedin").warning("empty page at start=10 (the end of the results, or throttled)")
        return Frame(errors={"indeed": REFUSAL}, warnings={"naukri": [REFUSAL]})

    scrape.side_effect = answer
    with Store(tmp_path / "test.db") as store:
        result, = fetch_all([source(tmp_path, boards.LinkedIn)], store)
        assert store.last_fetches()[0]["outcome"] == "ok"
    assert scrape.call_count == 2
    assert result.found == 0 and not result.error and not result.warning


@pytest.mark.parametrize("failure", [
    Frame(errors={"indeed": "API error: token=secret"}),
    RuntimeError("request failed at https://user:secret@example.org"),
])
def test_provider_failures_keep_earlier_jobs_and_never_echo_credentials(tmp_path, scrape, caplog, failure):
    caplog.set_level(logging.DEBUG)
    scrape.side_effect = [Frame([ROW]), failure]
    with Store(tmp_path / "test.db") as store:
        result, = fetch_all([source(tmp_path)], store)
        assert result.added == 1 and result.warning and not result.error
        assert "secret" not in store.last_fetches()[0]["error"]
    assert "secret" not in caplog.text and "secret" not in result.warning
