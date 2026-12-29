from datetime import datetime, timezone

import pytest

from hirejutsu import sources
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.sources.boards import Indeed
from hirejutsu.store import Store


class Demo(Source):
    name = "demo"

    def fetch(self):
        return [Job("demo", str(n), f"Engineer {n}", "Acme", f"https://x/{n}") for n in range(3)]


class Broken(Source):
    name = "broken"
    defaults = {"enabled": False}

    def fetch(self):
        raise RuntimeError("site is down")


class Partial(Source):
    name = "partial"
    defaults = {"enabled": False}

    def fetch(self):
        self.warning = "1 of 2 boards failed"
        return [Job("partial", "1", "Engineer", "Acme", "https://x/1")]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo, "broken": Broken, "partial": Partial})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])


def test_fetch_saves_jobs(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "fetch"]) == 0
    out = capsys.readouterr().out
    assert "demo" in out
    with Store(tmp_path / "hirejutsu.db") as store:
        assert len(store.find_jobs()) == 3


def test_fetch_named_source_reports_error(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "fetch", "--source", "broken"]) == 1
    assert "site is down" in capsys.readouterr().out


def test_retry_only_fetches_enabled_sources_after_a_failure(tmp_path, capsys):
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("demo", now, 1, 0, 0, "offline")
        store.log_fetch("broken", now, 1, 0, 0, "offline")
        store.log_fetch("partial", now, 1, 1, 1, warning="check one board")
        assert store.failed_sources() == ["broken", "demo"]
    assert main(["--home", str(tmp_path), "fetch", "--retry-failed"]) == 0
    output = capsys.readouterr().out
    assert "demo" in output and "broken" not in output
    assert main(["--home", str(tmp_path), "fetch", "--retry-failed"]) == 0
    assert "No failed sources" in capsys.readouterr().out


def test_errors_keep_square_brackets(tmp_path, capsys, monkeypatch):
    def fail(self):
        raise RuntimeError("needs [extra]")

    monkeypatch.setattr(Broken, "fetch", fail)
    main(["--home", str(tmp_path), "fetch", "-s", "broken"])
    assert "[extra]" in capsys.readouterr().out
    main(["--home", str(tmp_path), "sources"])
    assert "[extra]" in capsys.readouterr().out


def test_fetch_shows_partial_failure(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "fetch", "-s", "partial"]) == 0
    assert "1 of 2 boards failed" in capsys.readouterr().out


def test_sources_replaces_old_provider_instructions_with_retry_guidance(tmp_path, capsys):
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("demo", datetime.now(timezone.utc), 1, 0, 0, "HTTP 429 (blocked: use a proxy)")
    assert main(["--home", str(tmp_path), "sources"]) == 0
    output = capsys.readouterr().out
    assert "429" in output and "Wait" in output
    assert "proxy" not in output


@pytest.mark.parametrize("note", [
    "API error: Authorization=secret",
    "Skipped conflicting posting IDs (secret).",
    "Skipped conflicting posting IDs (1). secret",
])
def test_sources_keeps_credentials_out_of_old_board_errors(tmp_path, capsys, monkeypatch, note):
    monkeypatch.setitem(sources.SOURCES, "indeed", Indeed)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("indeed", datetime.now(timezone.utc), 1, 0, 0, note)
    assert main(["--home", str(tmp_path), "sources"]) == 0
    output = capsys.readouterr().out
    assert "indeed" in output and "secret" not in output


@pytest.mark.parametrize("prefix", ["", "HTTP 429 (blocked: use a proxy) "])
def test_sources_keeps_partial_outcome_and_local_conflict_count(tmp_path, capsys, monkeypatch, prefix):
    monkeypatch.setitem(sources.SOURCES, "indeed", Indeed)
    monkeypatch.setenv("COLUMNS", "180")
    conflicts = "Skipped conflicting posting IDs (1)."
    with Store(tmp_path / "hirejutsu.db") as store:
        store.log_fetch("indeed", datetime.now(timezone.utc), 1, 2, 1, warning=prefix + conflicts)
    assert main(["--home", str(tmp_path), "sources"]) == 0
    output = capsys.readouterr().out
    line = next(line for line in output.splitlines() if "indeed" in line)
    assert "Outcome" in output and "partial" in line and conflicts in output
    assert "could not complete" not in output and "proxy" not in output


def test_fetch_unknown_source(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "fetch", "-s", "nope"]) == 2
    assert "Unknown source" in capsys.readouterr().out


def test_sources_lists_enabled_state_and_last_fetch(tmp_path, capsys):
    main(["--home", str(tmp_path), "fetch"])
    capsys.readouterr()
    assert main(["--home", str(tmp_path), "sources"]) == 0
    lines = capsys.readouterr().out.splitlines()
    demo = next(line for line in lines if "demo" in line)
    broken = next(line for line in lines if "broken" in line)
    assert "yes" in demo and "3" in demo
    assert "no" in broken
