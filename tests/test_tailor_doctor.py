from hirejutsu import schedule, sources
from hirejutsu.app import App
from hirejutsu.doctor import FAIL, OK, WARN, check_tailor, run_checks


def write_home(tmp_path, bank=None):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    if bank is not None:
        (tmp_path / "resume.yaml").write_text(bank, encoding="utf-8")


def test_doctor_counts_the_jobs_and_bullets_in_the_bank(tmp_path):
    write_home(tmp_path, "work:\n  - title: Engineer\n    bullets: [Built it., Ran it.]\n"
                         "projects:\n  - {name: Blog, bullets: [Wrote it.]}\n")
    assert check_tailor(App(tmp_path)) == (OK, "tailor", "1 job and 3 bullets in resume.yaml")


def test_doctor_says_how_to_start_the_bank(tmp_path):
    write_home(tmp_path)
    assert check_tailor(App(tmp_path)) == (
        WARN, "tailor", "no resume.yaml, run 'hirejutsu tailor --init' to start it from your resume",
    )


def test_a_bank_without_bullets_is_a_warning(tmp_path):
    write_home(tmp_path, "work: []\n")
    assert check_tailor(App(tmp_path)) == (WARN, "tailor", "no bullets in resume.yaml yet, add yours under work")


def test_doctor_reports_a_mistake_in_the_bank(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)
    write_home(tmp_path, "work:\n  - {company: Acme}\n")
    found = {part: (status, detail) for status, part, detail in run_checks(App(tmp_path))}
    assert found["tailor"][0] == FAIL
    assert "'work' entry 1" in found["tailor"][1]
