"""What the Settings screen gets and saves: the settings people change most, in config.yaml."""

import json
import os

import pytest

from hirejutsu.config import template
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
    # Unless a field has a shorter one of its own.
    assert found["ranking.remote_from"]["hint"].startswith("Places that include you, like India, APAC, Asia.")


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
