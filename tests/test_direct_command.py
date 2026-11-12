from datetime import date

import pytest
import yaml

from hirejutsu import sources
from hirejutsu.cli import main
from hirejutsu.models import Job
from hirejutsu.sources import Source


class LinkedIn(Source):
    name = "linkedin"
    label = "LinkedIn"

    def fetch(self):
        return [Job("linkedin", "1", "Python Engineer", "Acme", "https://www.linkedin.com/jobs/view/1",
                    description="Python. Apply at https://jobs.lever.co/acme/1")]


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", {"linkedin": LinkedIn})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Python developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text(
        "resume: resume.txt\nprofile:\n  skills: [python]\ncompanies:\n  builtin: false\n", encoding="utf-8"
    )
    return tmp_path


def test_run_adds_the_careers_page_a_job_board_pick_names(home, capsys):
    assert main(["--home", str(home), "run"]) == 0
    assert "Added Acme (lever:acme) from a pick on LinkedIn." in capsys.readouterr().out
    assert yaml.safe_load((home / "companies.yaml").read_text(encoding="utf-8"))["lever"] == {"acme": "Acme"}
    report = (home / "reports" / f"{date.today().isoformat()}.md").read_text(encoding="utf-8")
    assert "- Apply on Acme's careers page: https://jobs.lever.co/acme" in report


def test_run_leaves_a_broken_companies_file_alone(home, capsys):
    (home / "companies.yaml").write_text("lever: [\n", encoding="utf-8")
    assert main(["--home", str(home), "run"]) == 0
    assert "Added" not in capsys.readouterr().out
    assert (home / "companies.yaml").read_text(encoding="utf-8") == "lever: [\n"
    assert (home / "reports" / f"{date.today().isoformat()}.md").exists()
