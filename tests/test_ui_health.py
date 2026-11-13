"""What the Health screen gets: the checks doctor makes, and a test message to the notify channels."""

import pytest

from hirejutsu import schedule, sources
from hirejutsu.models import Job
from hirejutsu.sources import Source
from hirejutsu.ui import api
from uiclient import AppClient

# The app's routes, found before the fake sources leave pkgutil nothing to find.
ROUTES = api.routes()


class Demo(Source):
    name = "demo"

    def fetch(self):
        return [Job("demo", "1", "Python Engineer", "Acme", "https://x/1", description="python")]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    """One source, and a PC with nothing scheduled, whose real scheduler no test asks."""
    monkeypatch.setattr(sources, "SOURCES", {"demo": Demo})
    monkeypatch.setattr(sources.pkgutil, "iter_modules", lambda path: [])
    monkeypatch.setattr(schedule, "status", lambda: None)
    monkeypatch.setattr(schedule, "watch_status", lambda: None)


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Backend Engineer\nPython, Django, PostgreSQL, Docker, AWS", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home, ROUTES) as client:
        yield client


def test_health_has_every_check_doctor_makes(client):
    checks = client.get("/api/health")["checks"]
    assert [check["part"] for check in checks] == [
        "python", "config", "resume", "applicant", "sources", "last fetch", "schedule", "notify", "ai", "outreach",
        "referrals", "tailor", "sites",
    ]
    found = {check["part"]: check for check in checks}
    assert found["sources"] == {"status": "ok", "part": "sources", "detail": "1 on: demo"}
    assert found["schedule"] == {
        "status": "warn", "part": "schedule", "detail": "not scheduled, run 'hirejutsu schedule install'",
    }


def test_health_of_a_new_data_folder_says_to_start_with_init(tmp_path):
    with AppClient(tmp_path, ROUTES) as client:
        checks = client.get("/api/health")["checks"]
    assert [(check["part"], check["status"]) for check in checks] == [("python", "ok"), ("config", "fail")]
    assert "hirejutsu init" in checks[1]["detail"]
