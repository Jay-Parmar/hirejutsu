from fakes import fixture

from hirejutsu import schedule, sources
from hirejutsu.app import App
from hirejutsu.doctor import FAIL, OK, WARN, check_referrals, run_checks


def write_home(tmp_path, extra=""):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n" + extra, encoding="utf-8")


def add_connections(tmp_path):
    (tmp_path / "Connections.csv").write_text(fixture("linkedin_connections.csv"), encoding="utf-8")


def test_doctor_counts_your_connections_and_their_companies(tmp_path):
    write_home(tmp_path)
    add_connections(tmp_path)
    (tmp_path / "people.yaml").write_text("- {name: Anita Rao, company: Globex}\n", encoding="utf-8")
    assert check_referrals(App(tmp_path)) == (OK, "referrals", "3 connections at 3 companies, 1 in people.yaml")


def test_doctor_says_how_to_get_your_connections(tmp_path):
    write_home(tmp_path)
    assert check_referrals(App(tmp_path)) == (
        WARN, "referrals", "no Connections.csv, get it from LinkedIn: Settings > Data privacy > Get a copy of your data",
    )


def test_doctor_checks_the_search_key_when_the_search_is_on(tmp_path, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    write_home(tmp_path, "referrals:\n  search: tavily\n")
    add_connections(tmp_path)
    assert check_referrals(App(tmp_path)) == (FAIL, "referrals", "search is tavily, but TAVILY_API_KEY is not set")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    assert check_referrals(App(tmp_path)) == (OK, "referrals", "3 connections at 3 companies, tavily search")


def test_doctor_reports_a_mistake_in_people_yaml(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    write_home(tmp_path)
    (tmp_path / "people.yaml").write_text("- {name: Anita Rao}\n", encoding="utf-8")
    found = {part: (status, detail) for status, part, detail in run_checks(App(tmp_path))}
    assert found["referrals"][0] == FAIL
    assert "needs a name and company" in found["referrals"][1]
