import pytest

from hirejutsu import schedule, sources
from hirejutsu.app import App
from hirejutsu.doctor import FAIL, OK, check_resume, run_checks


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)


def write_home(tmp_path, versions):
    (tmp_path / "resume.txt").write_text(
        "Backend Engineer, Acme, 2018 - 2024\nPython, Django, PostgreSQL, Docker, AWS", encoding="utf-8"
    )
    (tmp_path / "config.yaml").write_text(f"resume: resume.txt\nresumes: {versions}\n", encoding="utf-8")


def test_doctor_counts_the_resume_versions_it_read(tmp_path):
    write_home(tmp_path, "[backend.txt, data.md]")
    (tmp_path / "backend.txt").write_text("Go and Kubernetes", encoding="utf-8")
    (tmp_path / "data.md").write_text("Spark and SQL", encoding="utf-8")
    status, part, detail = check_resume(App(tmp_path))
    assert (status, part) == (OK, "resume")
    assert detail.endswith("Backend Engineer, 6 years, 2 more versions")


def test_doctor_fails_when_a_resume_version_cant_be_read(tmp_path):
    write_home(tmp_path, "[gone.pdf]")
    found = {part: (status, detail) for status, part, detail in run_checks(App(tmp_path))}
    assert found["resume"][0] == FAIL
    assert "Resume version not found at" in found["resume"][1]
    assert "gone.pdf" in found["resume"][1]
