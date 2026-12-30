"""The complete recent-jobs-to-unsent-drafts workflow, with network calls replaced."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest
import yaml

from fakes import FakeClient, http_error
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.commands.linkedin import cached_window_jobs, saved_today_jobs
from hirejutsu.contacts import Contact, Person
from hirejutsu.models import Job
from hirejutsu.sources.boards import LinkedIn
from hirejutsu.store import Store


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "resume.txt").write_text("Backend Engineer\nPython Django PostgreSQL\n3 years experience", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n", encoding="utf-8")
    config = {"resume": "resume.txt", "profile": {"titles": ["Backend Engineer"], "years": 3,
              "locations": ["remote", "Bangalore", "Pune"]},
              "search": {"keywords": ["Python", "Django"]},
              "ranking": {"require_keywords": ["Python"]},
              "linkedin_outreach": {"remote_locations": ["India"]}}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setattr(App, "client", property(lambda app: FakeClient()))
    return tmp_path


@pytest.fixture
def finder(monkeypatch):
    class FakeFinder:
        instances = []

        def __init__(self, client, search_key="", **kwargs):
            self.kwargs = kwargs
            self.warnings = ["Example public page was unavailable; coverage is incomplete"]
            self.instances.append(self)

        def contacts(self, job):
            return [Contact("jane@acme.com", "https://acme.com/careers", "site", "Jane Doe"),
                    Contact("jobs@acme.com", job.url, "stated")]

        def recruiters(self, company):
            return [Person("Jane Doe", "Recruiter", "https://linkedin.com/in/jane")]

    monkeypatch.setattr("hirejutsu.commands.linkedin.Finder", FakeFinder)
    return FakeFinder


def job(key="1", **kwargs):
    now = datetime.now(timezone.utc)
    fields = {"location": "Bangalore", "description": "Python Django PostgreSQL", "posted_at": now,
              "tags": ["linkedin-window-hours:24", f"linkedin-fetched-at:{now.isoformat()}",
                       "linkedin-date-precision:timestamp"]}
    fields.update(kwargs)
    return Job("linkedin", key, "Backend Engineer", "Acme", f"https://linkedin.com/jobs/view/{key}", **fields)


def run(home, *args):
    return main(["--home", str(home), "linkedin-outreach", *args])


def manifest(home):
    path = next((home / "reports").glob("linkedin-outreach-*/drafts.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def test_fetch_window_full_coverage_and_individual_drafts(home, finder, monkeypatch, capsys):
    sources = []

    def fetch(source):
        sources.append(source)
        assert len(source.searches()) == 6
        assert {search["hours_old"] for search in source.searches()} == {24}
        assert all(search["fetch_description"] for search in source.searches())
        assert set(search["location"] for search in source.searches()) == {"Bangalore", "Pune", "India"}
        return [job()]

    monkeypatch.setattr(LinkedIn, "fetch", fetch)
    assert run(home) == 0
    data = manifest(home)
    assert data["counts"]["recipient_drafts"] == 2
    for record in data["drafts"]:
        assert job().url in record["body"]
        assert "Please refer me for this role or any other opportunities" in record["body"]
        assert "short call" not in record["body"]
        assert "attached my resume" not in record["body"]
    assert {draft["email"] for draft in data["drafts"]} == {"jane@acme.com", "jobs@acme.com"}
    assert data["metadata"]["warnings"] == finder.instances[0].warnings
    assert finder.instances[0].kwargs == {"search_provider": "duckduckgo", "include_guesses": False, "max_people": 20}
    with Store(home / "hirejutsu.db") as store:
        assert store.get_job(1).status == "new"
        assert store.history(1) == []
        assert store.pick_count() == 0
    assert "send them yourself" in capsys.readouterr().out
    assert "linkedin" not in yaml.safe_load((home / "config.yaml").read_text()).get("sources", {})


def test_no_fetch_reuses_window_without_earlier_daily_pick_exclusion(home, finder, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job()], datetime.now(timezone.utc))
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: pytest.fail("Must not fetch"))
    assert run(home, "--no-fetch", "--search", "none") == 0
    assert manifest(home)["metadata"]["cached"] is True
    assert finder.instances[0].kwargs["search_provider"] == "none"


def test_no_fetch_does_not_accept_arbitrary_old_linkedin_rows(home, finder, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job(tags=[])], datetime.now(timezone.utc))
    assert run(home, "--no-fetch") == 1
    assert "No reusable LinkedIn window results" in capsys.readouterr().out


def test_saved_today_uses_existing_dated_jobs_and_discloses_missing_details(home, finder, monkeypatch):
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job("today", posted_at=today, tags=[]), job("old", posted_at=today-timedelta(days=1), tags=[])], now)
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: pytest.fail("Must not request LinkedIn"))
    assert run(home, "--saved-today") == 0
    data = manifest(home)
    assert {row["job_key"] for row in data["jobs"]} == {"linkedin:today"}
    assert data["metadata"]["selection"] == "saved_linkedin_publication_dates_today"
    assert any("eligibility details may be missing" in warning for warning in data["metadata"]["warnings"])


def test_saved_date_is_not_a_precise_time_for_shorter_windows():
    now = datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
    row = job("today", posted_at=now.replace(hour=0), tags=[])
    row.last_seen = now-timedelta(minutes=10)
    assert saved_today_jobs([row], 24, now) == [row]
    assert saved_today_jobs([row], 2, now) == []


def test_saved_listings_need_a_description_even_inside_the_window():
    listing = job(description="  ")
    now = datetime.now(timezone.utc)
    listing.last_seen = now
    assert cached_window_jobs([listing], 24, now) == []
    assert saved_today_jobs([listing], 24, now) == []


def test_a_summary_alone_cannot_trigger_contact_research(home, finder, monkeypatch):
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: [job(description="")])
    assert run(home) == 0
    report = manifest(home)
    assert report["metadata"]["candidate_jobs"] == 0
    assert any("without descriptions" in note for note in report["metadata"]["warnings"])
    assert report["drafts"] == []


def test_verified_company_site_works_without_a_search_provider(home, monkeypatch):
    config_path = home / "config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["linkedin_outreach"]["company_sites"] = {"Acme": "https://acme.com/contactus"}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    client = FakeClient({"https://acme.com/contactus": "<p>For job opportunities: future@acme.com</p>"})
    monkeypatch.setattr(App, "client", property(lambda app: client))
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job()], datetime.now(timezone.utc))
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: pytest.fail("Must not request LinkedIn"))
    assert run(home, "--no-fetch", "--search", "none") == 0
    data = manifest(home)
    assert [draft["email"] for draft in data["drafts"]] == ["future@acme.com"]
    assert data["drafts"][0]["contact_source_url"] == "https://acme.com/contactus"
    assert not any("duckduckgo" in call[1] for call in client.calls)


def test_applied_and_emailed_jobs_excluded(home, finder, monkeypatch):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job("1"), job("2"), job("3")], datetime.now(timezone.utc))
        store.set_status(1, "applied")
        store.add_note(2, "Emailed jane@acme.com")
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: [job("1"), job("2"), job("3")])
    assert run(home) == 0
    assert {item["job_id"] for item in manifest(home)["jobs"]} == {3}


def test_previously_applied_role_stays_excluded_after_a_status_reset(home, finder):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job()], datetime.now(timezone.utc))
        store.set_status(1, "applied")
        store.set_status(1, "saved")
    assert run(home, "--no-fetch") == 0
    assert manifest(home)["counts"]["jobs"] == 0


@pytest.mark.parametrize("action", ["applied", "emailed", "skipped"])
def test_alias_of_manually_tracked_linkedin_job_is_not_researched(home, finder, action):
    alias = Job("manual", "pasted", "Backend Engineer", "Acme",
                "https://in.linkedin.com/jobs/view/backend-engineer-acme-123/?trk=jobs")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([alias, job("123"), job("1234")], datetime.now(timezone.utc))
        if action == "applied":
            store.set_status(1, "applied")
            store.set_status(1, "saved")
        elif action == "skipped":
            store.set_status(1, "skipped")
        else:
            store.add_note(1, "Emailed jobs@acme.com")
    assert run(home, "--no-fetch") == 0
    report = manifest(home)
    assert report["metadata"]["candidate_jobs"] == 1
    assert [row["job_key"] for row in report["jobs"]] == ["linkedin:1234"]


@pytest.mark.parametrize("rewrite_body, keep", [
    ("Can we have a short call?", False),
    ("Let's set up a call. " + job().url, False),
    ("I build Django services. " + job().url, True),
])
def test_rewrite_preserves_the_job_link_and_direct_referral(home, finder, monkeypatch, rewrite_body, keep):
    with (home / "config.yaml").open("a", encoding="utf-8") as stream:
        stream.write("\noutreach:\n  ai: true\n")
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([job()], datetime.now(timezone.utc))

    requests = []

    def provider(system, prompt, settings, client, *, store, task):
        requests.append((task, prompt))
        return rewrite_body

    monkeypatch.setattr("hirejutsu.ai.ask", provider)
    assert run(home, "--no-fetch") == 0
    assert run(home, "--no-fetch") == 0
    assert len(requests) == 1 and requests[0][0] == "email"
    assert "Please refer me" not in requests[0][1]
    assert run(home, "--no-fetch", "--refresh") == 0
    assert len(requests) == 2
    body = manifest(home)["drafts"][0]["body"]
    assert job().url in body and body.count("Please refer me") == 1
    assert (rewrite_body in body) is keep


def test_normal_matching_filters_still_apply(home, finder, monkeypatch):
    monkeypatch.setattr(LinkedIn, "fetch", lambda source: [job("1", location="New York"), job("2", description="Java only")])
    assert run(home) == 0
    assert manifest(home)["counts"]["jobs"] == 0


def test_source_error_is_not_presented_as_success(home, finder, monkeypatch, capsys):
    def failed(source):
        raise http_error(429, "https://linkedin.com/jobs")
    monkeypatch.setattr(LinkedIn, "fetch", failed)
    assert run(home) == 1
    assert "429" in capsys.readouterr().out
    assert not (home / "reports").exists()


def test_partial_fetch_records_attempts_and_block_warning(home, finder, monkeypatch):
    calls = []

    def scrape(**query):
        calls.append(query)
        if len(calls) == 2:
            logging.getLogger("jobspy.linkedin").warning("HTTP 429 blocked")
            return []
        return [{"id": "li-one", "title": "Backend Engineer", "company": "Acme",
                 "job_url": "https://linkedin.com/jobs/view/1", "location": "Bangalore",
                 "description": "Python Django PostgreSQL", "date_posted": datetime.now(timezone.utc).date()}]

    monkeypatch.setattr("hirejutsu.sources.boards._scrape", scrape)
    monkeypatch.setattr("hirejutsu.sources.boards.time.sleep", lambda seconds: None)
    assert run(home) == 0
    data = manifest(home)
    assert len(calls) == 2
    assert len(data["metadata"]["planned_searches"]) == 6
    assert len(data["metadata"]["attempted_searches"]) == 2
    assert len(data["metadata"]["completed_searches"]) == 1
    assert any("429" in warning for warning in data["metadata"]["warnings"])
    assert data["counts"]["jobs"] == 1


def test_window_cache_checks_fetch_age_precision_and_requested_window():
    now = datetime.now(timezone.utc)
    stale = job("stale", tags=["linkedin-window-hours:24", f"linkedin-fetched-at:{(now-timedelta(hours=2)).isoformat()}"])
    broad = job("broad", tags=["linkedin-window-hours:48", f"linkedin-fetched-at:{now.isoformat()}"])
    good = job("good", tags=["linkedin-window-hours:24", f"linkedin-fetched-at:{now.isoformat()}"])
    invalid = job("invalid", tags=["linkedin-window-hours:24", "linkedin-fetched-at:not-a-date"])
    assert cached_window_jobs([stale, broad, good, invalid], 24, now) == [good]


def test_exact_post_times_expire_while_day_only_dates_keep_server_provenance():
    now = datetime.now(timezone.utc)
    tags = ["linkedin-window-hours:24", f"linkedin-fetched-at:{(now-timedelta(minutes=30)).isoformat()}"]
    expired = job("expired", posted_at=now-timedelta(hours=24, minutes=15),
                  tags=[*tags, "linkedin-date-precision:timestamp"])
    yesterday = job("day", posted_at=now-timedelta(hours=24, minutes=15),
                    tags=[*tags, "linkedin-date-precision:day"])
    assert cached_window_jobs([expired, yesterday], 24, now) == [yesterday]


@pytest.mark.parametrize("args", [("--hours", "0"), ("--limit", "-1"), ("--max-searches", "abc")])
def test_invalid_cli_limits_fail_before_network(home, args):
    with pytest.raises(SystemExit) as exc:
        run(home, *args)
    assert exc.value.code == 2


def test_config_limits_are_validated(home, finder, capsys):
    with (home / "config.yaml").open("a", encoding="utf-8") as stream:
        stream.write("\nlinkedin_outreach:\n  hours: 0\n")
    assert run(home) == 2
    assert "linkedin_outreach.hours" in capsys.readouterr().out
