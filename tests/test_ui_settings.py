"""What the Settings screen gets and saves: the settings people change most, in config.yaml."""

import json
import os
import queue
from datetime import datetime, timezone

import pytest

from hirejutsu.config import template
from hirejutsu.models import Job
from hirejutsu.store import Store
from hirejutsu.ui.api import settings
from hirejutsu.yamlfile import comments
from uiclient import AppClient

CONFIG = """\
# Mine
resume: cv.txt
profile:
  titles: [Backend Engineer]  # what I want
  years: 5
  locations:
    - remote
    - Pune
ranking:
  top: 12
notify:
  email:
    enabled: true
    password_env: MY_MAIL_PASSWORD
"""


@pytest.fixture
def client(tmp_path):
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    with AppClient(tmp_path) as client:
        yield client


def fields(data: dict) -> dict:
    """The fields of every group, by key."""
    return {field["key"]: field for group in data["groups"] for field in group["fields"]}


def test_the_settings_come_in_groups(tmp_path, client):
    data = client.get("/api/settings")
    assert data["file"] == str(tmp_path / "config.yaml")
    assert [group["name"] for group in data["groups"]] == [
        "What you are looking for", "Ranking and filters", "Fresh job alerts", "Notifications",
        "Recruiter emails and referrals",
    ]
    assert [field["key"] for field in data["groups"][0]["fields"]] == [
        "profile.titles", "profile.skills", "profile.years", "profile.locations", "ranking.remote_from",
        "ranking.languages", "ranking.notice_days",
    ]


def test_each_setting_has_its_value_as_its_box_shows_it(client):
    found = fields(client.get("/api/settings"))
    assert found["profile.titles"] == {
        "key": "profile.titles", "label": "Target titles", "kind": "list", "value": "Backend Engineer",
        "hint": "Roles you want. Leave empty to use the titles found in your resume.",
    }
    assert [found[key]["value"] for key in ("profile.locations", "profile.years", "ranking.top")] == [
        "remote, Pune", "5", "12",
    ]
    # Settings the config leaves out have their defaults.
    assert [found[key]["value"] for key in ("ranking.languages", "ranking.min_score", "ranking.notice_days")] == [
        "English", "0", "",
    ]
    assert (found["notify.email.enabled"]["value"], found["notify.telegram.enabled"]["value"]) == (True, False)
    assert found["ranking.location_mode"]["choices"] == [["filter", "filter"], ["score", "score"]]
    assert found["outreach.search"]["choices"] == [["", "off"], ["tavily", "tavily"]]
    assert (found["notify.email.port"]["part"], found["notify.ntfy.topic"]["part"]) == ("Email", "ntfy")


def test_the_hints_come_from_the_starter_config(client):
    found = fields(client.get("/api/settings"))
    hints = comments(template())
    assert found["ranking.top"]["hint"] == hints["ranking.top"] == "How many jobs to pick each day."
    assert found["notify.email.security"]["hint"] == hints["notify.email.security"]
    # Unless a field has a shorter one of its own, or one that names the boxes of the screen, not config keys.
    assert found["ranking.remote_from"]["hint"].startswith("Places that include you, like India, APAC, Asia.")
    assert found["ranking.prefer_remote"]["hint"].startswith("When remote is one of your places,")
    assert found["ranking.salary_currency"]["hint"].startswith("Currency of the lowest salary,")


def test_without_a_config_the_settings_are_those_of_the_starter_config(tmp_path):
    with AppClient(tmp_path) as client:
        found = fields(client.get("/api/settings"))
    assert (found["notify.email.host"]["value"], found["profile.locations"]["value"]) == ("smtp.gmail.com", "remote")
    assert not (tmp_path / "config.yaml").exists()


def test_a_secret_says_whether_it_is_set_and_never_what_it_is(client, monkeypatch):
    monkeypatch.setenv("MY_MAIL_PASSWORD", "hunter2")
    monkeypatch.delenv("HIREJUTSU_TELEGRAM_TOKEN", raising=False)
    data = client.get("/api/settings")
    found = fields(data)
    password = found["notify.email.password_env"]
    assert (password["kind"], password["value"], password["status"]) == ("secret", "MY_MAIL_PASSWORD", "set")
    assert found["notify.telegram.bot_token_env"]["status"] == "missing"
    assert found["notify.ntfy.token_env"]["status"] == "none"
    assert "hunter2" not in json.dumps(data)


def test_a_secret_written_in_the_config_says_so_and_stays_there(tmp_path, client):
    (tmp_path / "config.yaml").write_text("notify:\n  slack:\n    webhook_url: https://hooks.slack.com/x\n",
                                          encoding="utf-8")
    data = client.get("/api/settings")
    assert fields(data)["notify.slack.webhook_url_env"]["status"] == "config"
    assert "hooks.slack.com" not in json.dumps(data)


def test_a_group_with_secrets_says_how_to_set_them(client):
    hints = {group["name"]: group["hint"] for group in client.get("/api/settings")["groups"]}
    assert hints["Notifications"].startswith("Passwords, tokens and keys are kept in environment variables")
    assert ("setx NAME value" if os.name == "nt" else "export NAME=value") in hints["Notifications"]
    assert hints["Recruiter emails and referrals"] == hints["Notifications"]
    assert hints["What you are looking for"] == ""


def saved(home) -> str:
    return (home / "config.yaml").read_text(encoding="utf-8")


def test_saving_changes_only_the_lines_of_the_settings_that_changed(tmp_path, client):
    answer = client.post("/api/settings", {"values": {
        "profile.titles": "Backend Engineer, Data Engineer", "profile.years": "5", "ranking.top": " 15 ",
        "ranking.prefer_remote": True, "profile.locations": "remote,Pune,, Mumbai",
    }})
    assert answer == {"saved": ["profile.titles", "ranking.top", "ranking.prefer_remote", "profile.locations"]}
    expected = CONFIG.replace("  titles: [Backend Engineer]  #", "  titles: [Backend Engineer, Data Engineer]  #")
    expected = expected.replace("  locations:\n    - remote\n    - Pune\n", "  locations: [remote, Pune, Mumbai]\n")
    assert saved(tmp_path) == expected.replace("  top: 12\n", "  top: 15\n  prefer_remote: true\n")


def test_a_setting_as_it_was_is_not_written(tmp_path, client):
    values = {"ranking.languages": "English", "ranking.min_score": "0", "profile.years": "5.0",
              "notify.email.enabled": True}
    assert client.post("/api/settings", {"values": values}) == {"saved": []}
    assert saved(tmp_path) == CONFIG


def test_an_emptied_setting_is_written_empty(tmp_path, client):
    client.post("/api/settings", {"values": {"profile.years": "", "profile.titles": " "}})
    assert saved(tmp_path) == CONFIG.replace("[Backend Engineer]  #", "[]  #").replace("  years: 5\n", "  years:\n")


def test_saving_without_a_config_starts_from_the_starter_config(tmp_path):
    with AppClient(tmp_path) as client:
        answer = client.post("/api/settings", {"values": {"profile.locations": "remote, Bengaluru"}})
    assert answer == {"saved": ["profile.locations"]}
    assert saved(tmp_path) == template().replace("  locations: [remote]\n", "  locations: [remote, Bengaluru]\n")


def test_wrong_values_come_back_with_what_is_wrong_and_nothing_is_saved(tmp_path, client):
    answer = client.post("/api/settings", {"values": {
        "ranking.top": "ten", "ranking.per_company": "2.5", "ranking.min_score": "1.5", "profile.years": "-1",
        "ranking.min_salary": "nan", "notify.email.port": "", "ranking.location_mode": "never",
        "outreach.search": "google", "notify.email.password_env": "my password", "profile.titles": "Data Engineer",
    }})
    assert answer == {"errors": {
        "ranking.top": "Enter a whole number from 1 to 100",
        "ranking.per_company": "Enter a whole number from 1 to 100",
        "ranking.min_score": "Enter a number from 0 to 1",
        "profile.years": "Enter a number from 0 to 60, or leave it empty",
        "ranking.min_salary": "Enter a number of 0 or more, or leave it empty",
        "ranking.location_mode": "Choose filter or score",
        "outreach.search": "Choose off or tavily",
        "notify.email.password_env": "Use letters, digits and _ only, like HIREJUTSU_SMTP_PASSWORD",
    }}
    assert client.post("/api/settings", {"values": {"ranking.top": ""}}) == {
        "errors": {"ranking.top": "Enter a whole number from 1 to 100"},
    }
    assert saved(tmp_path) == CONFIG


def test_a_value_of_the_wrong_kind_is_refused(client):
    answer = client.post("/api/settings", {"values": {"ranking.prefer_remote": "yes", "ranking.top": 12}})
    assert answer == {"errors": {"ranking.prefer_remote": "Choose on or off", "ranking.top": "Send it as text"}}
    for body, error in (({"values": {"ranking.weights": "1"}}, "Unknown setting ranking.weights"),
                        ({"values": ["ranking.top"]}, "Send the settings to save"), ({}, "Send the settings to save")):
        response = client.send("POST", "/api/settings", body)
        assert (response.status, response.json) == (400, {"error": error})


def test_a_config_that_can_not_be_changed_here_says_so(tmp_path, client):
    (tmp_path / "config.yaml").write_text("ranking:\n  top: 10\n  top: 12\n", encoding="utf-8")
    response = client.send("POST", "/api/settings", {"values": {"ranking.top": "15"}})
    assert (response.status, response.json) == (
        400, {"error": "Can't change ranking.top in config.yaml here. Open config.yaml to change it."}
    )


def test_open_config_yaml_opens_it_in_your_editor(tmp_path, client, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(settings, "edit_file", opened.put)
    assert client.post("/api/settings/open") == {}
    assert opened.get(timeout=10) == tmp_path / "config.yaml"
    assert saved(tmp_path) == CONFIG
    assert client.send("GET", "/api/settings/open").status == 405


def test_open_config_yaml_starts_it_when_there_is_none(tmp_path, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(settings, "edit_file", opened.put)
    with AppClient(tmp_path) as client:
        client.post("/api/settings/open")
    assert opened.get(timeout=10) == tmp_path / "config.yaml"
    assert saved(tmp_path) == template()


def test_preview_compares_filters_without_saving_or_touching_picks(client, tmp_path):
    (tmp_path / "cv.txt").write_text("Python developer", encoding="utf8")
    now = datetime.now(timezone.utc)
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([
            Job("demo", "1", "Backend Engineer", "Acme", "https://example.org/1", "Pune"),
            Job("demo", "2", "Backend Engineer", "Beta", "https://example.org/2", "Delhi"),
        ], now)
    result = client.post("/api/settings/preview", {"values": {"profile.locations": "Delhi"}})
    assert result == {
        "available": 2, "before": 1, "after": 1,
        "added": {"count": 1, "examples": [{"id": 2, "title": "Backend Engineer", "company": "Beta",
                                            "reason": "Delhi is not one of your locations"}]},
        "removed": {"count": 1, "examples": [{"id": 1, "title": "Backend Engineer", "company": "Acme",
                                              "reason": "Pune is not one of your locations"}]},
    }
    assert saved(tmp_path) == CONFIG
    with Store(tmp_path / "hirejutsu.db") as store:
        assert store.picks(now.date()) == []
        assert store.histories() == {}


def test_preview_shows_only_a_few_examples_and_keeps_totals(client, tmp_path):
    (tmp_path / "cv.txt").write_text("Python developer", encoding="utf8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([Job("demo", str(i), "Backend Engineer", f"Acme {i}", f"https://example.org/{i}")
                           for i in range(9)], datetime.now(timezone.utc))
    result = client.post("/api/settings/preview", {"values": {"ranking.top": "1"}})
    assert result["after"] == 1
    assert result["removed"]["count"] == 8
    assert len(result["removed"]["examples"]) == 3
    assert result["removed"]["examples"][0]["reason"] == "below the daily cutoff"


def test_preview_validates_settings_and_handles_no_jobs(client, tmp_path):
    assert client.post("/api/settings/preview", {"values": {}}) == {"available": 0}
    result = client.post("/api/settings/preview", {"values": {"ranking.top": "1000"}})
    assert "ranking.top" in result["errors"]
    assert saved(tmp_path) == CONFIG
