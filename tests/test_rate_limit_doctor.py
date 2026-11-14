from hirejutsu import schedule, sources
from hirejutsu.app import App
from hirejutsu.doctor import OK, WARN, check_sites, run_checks
from hirejutsu.http import PAUSES_NAME, Pauses


def test_doctor_says_when_no_site_is_being_left_alone(tmp_path):
    assert check_sites(App(tmp_path)) == (OK, "sites", "none has asked hirejutsu to slow down")


def test_doctor_lists_the_sites_being_left_alone(tmp_path):
    pauses = Pauses(tmp_path / PAUSES_NAME)
    first = pauses.add("apply.workable.com", 82600)
    second = pauses.add("boards.example", None)
    assert check_sites(App(tmp_path)) == (
        WARN, "sites",
        "left alone after asking hirejutsu to slow down: "
        f"apply.workable.com until {first.astimezone():%d %b %H:%M}, "
        f"boards.example until {second.astimezone():%d %b %H:%M}",
    )


def test_doctor_checks_the_sites_with_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    assert "sites" in [part for _, part, _ in run_checks(App(tmp_path))]
