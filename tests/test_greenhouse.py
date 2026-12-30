from datetime import datetime, timedelta, timezone

import pytest

from fakes import FakeClient, board_config, fixture

from hirejutsu.companies import Company
from hirejutsu.errors import HirejutsuError
from hirejutsu.models import Job
from hirejutsu.pipeline import fetch_all
from hirejutsu.sources.greenhouse import Greenhouse
from hirejutsu.store import Store

LIST = "https://boards-api.greenhouse.io/v1/boards/stripe/jobs"
STRIPE = Company("greenhouse", "stripe", "Stripe")


def source(tmp_path, client, **search):
    search = {"max_age_days": 100000, **search}
    return Greenhouse(board_config(tmp_path, "greenhouse", {"stripe": "Stripe"}, search=search), client)


def test_list_maps_jobs(tmp_path):
    first, second, _ = source(tmp_path, FakeClient({LIST: fixture("greenhouse_jobs.json")})).board_jobs(STRIPE)
    assert first.source == "greenhouse"
    assert first.external_id == "8262032"
    assert first.title == "Bridge Product Accountant"
    assert first.company == "Stripe"
    assert first.url == "https://stripe.com/jobs/search?gh_jid=8262032"
    assert first.location == "Bengaluru"
    assert first.posted_at == datetime(2026, 10, 9, 5, 54, 16, tzinfo=timezone.utc)
    assert first.remote is None
    assert first.description == ""
    assert second.location == "Remote from the US"
    assert second.remote is True


def test_details_add_description_department_and_pay(tmp_path):
    detail = "https://boards-api.greenhouse.io/v1/boards/coinbase/jobs/8175363"
    listed = Job("greenhouse", "8175363", "Accelerations Programs Intern", "Coinbase", "https://example.com/8175363")
    client = FakeClient({detail: fixture("greenhouse_job.json")})
    job = source(tmp_path, client).job_details(Company("greenhouse", "coinbase", "Coinbase"), listed)
    assert job.description.startswith("Ready to do the most impactful work of your career? At Coinbase,")
    assert "&lt;" not in job.description and "<p>" not in job.description
    assert job.department == "Internships & Emerging Talent Positions"
    assert "US - Remote Zone 1 (Job Requisitions Only)" in job.tags
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (40.0, 40.0, "USD", "hour")
    assert job.location == "Hybrid - New York, NY"
    assert job.remote is False
    assert client.calls[0][2] == {"pay_transparency": "true"}


def test_update_dates_are_only_used_for_cache_invalidation(tmp_path):
    item = {"id": 42, "title": "Engineer", "updated_at": "2026-01-03T00:00:00Z"}
    client = FakeClient({LIST: {"jobs": [item]}, f"{LIST}/42": item})
    reader = source(tmp_path, client)
    listed, = reader.board_jobs(STRIPE)
    assert listed.posted_at is None
    listed.posted_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert reader.job_details(STRIPE, listed).posted_at == listed.posted_at


@pytest.mark.parametrize("label, period", [
    ("Monthly Base Pay", "month"), ("Daily Rate", "day"), ("Weekly Pay", "week"),
    ("Annual salary", "year"), ("Per project", ""), ("Base pay", ""),
])
def test_pay_period_comes_from_the_label(tmp_path, label, period):
    pay = {"title": label, "currency_type": "USD", "min_cents": 800_000, "max_cents": 1_000_000}
    job = source(tmp_path, FakeClient()).to_job(STRIPE, {"id": 1, "pay_input_ranges": [pay]})
    assert (job.salary_min, job.salary_max, job.salary_period) == (8_000, 10_000, period)


def test_regional_ranges_need_a_shared_unit_and_known_ceilings(tmp_path):
    reader = source(tmp_path, FakeClient())
    pay = {"title": "Annual salary", "currency_type": "USD", "min_cents": 8_000_000, "max_cents": 9_500_000}

    def bounds(**region):
        other = {**pay, "min_cents": 10_000_000, **region}
        job = reader.to_job(STRIPE, {"id": 1, "pay_input_ranges": [pay, other]})
        return job.salary_min, job.salary_max

    assert bounds(max_cents=12_000_000) == (80_000, 120_000)
    assert bounds(max_cents=None) == (80_000, None)
    assert bounds(max_cents=True) == (None, None)
    assert bounds(max_cents=12_000_000, currency_type="CAD") == (None, None)
    assert bounds(max_cents=12_000_000, title="Monthly pay") == (None, None)


def test_workplace_type_field_wins_over_location(tmp_path):
    item = {**fixture("greenhouse_jobs.json")["jobs"][0], "metadata": [
        {"id": 1, "name": "Workplace Type", "value": "Remote", "value_type": "single_select"},
        {"id": 2, "name": "Employment Type", "value": "Full-time", "value_type": "single_select"},
    ]}
    job = source(tmp_path, FakeClient()).to_job(STRIPE, item)
    assert job.remote is True
    assert job.employment_type == "Full-time"


def test_fetch_reads_details_only_for_matching_titles(tmp_path):
    listing = fixture("greenhouse_jobs.json")
    wanted = listing["jobs"][1]
    detail = {**wanted, "content": "&lt;p&gt;Python &amp;amp; SQL&lt;/p&gt;", "departments": [{"id": 1, "name": "Security"}]}
    client = FakeClient({LIST: listing, f"{LIST}/{wanted['id']}": detail})
    jobs = source(tmp_path, client, keywords=["Research Engineer"]).fetch()
    assert [(job.title, job.description, job.department) for job in jobs] == [
        ("Abuse Research Engineer", "Python & SQL", "Security"),
    ]
    assert [call[1] for call in client.calls] == [LIST, f"{LIST}/{wanted['id']}"]


def test_saved_details_follow_the_listing_even_when_the_publish_date_stays_the_same(tmp_path):
    item = {"id": 42, "title": "Engineer", "absolute_url": "https://example.org/42",
            "first_published": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"}
    client = FakeClient({LIST: {"jobs": [item]}, f"{LIST}/42": {**item, "content": "First"}})
    with Store(tmp_path / "hirejutsu.db") as store:
        for _ in range(2):
            fetch_all([source(tmp_path, client)], store)
        assert [call[1] for call in client.calls] == [LIST, f"{LIST}/42", LIST]
        item["updated_at"] = "2026-01-03T00:00:00Z"
        client.routes[f"{LIST}/42"] = {**item, "content": "Second"}
        fetch_all([source(tmp_path, client)], store)
        assert store.get_job(1).description == "Second"
        item.update(title="Senior Engineer", absolute_url="https://example.org/new/42")
        client.routes[f"{LIST}/42"] = {**item, "content": "Third"}
        fetch_all([source(tmp_path, client)], store)
        saved = store.get_job(1)
        assert (saved.title, saved.url, saved.description) == ("Senior Engineer", item["absolute_url"], "Third")


def hosted(tmp_path, boards):
    config = board_config(tmp_path, "greenhouse", {name: name.title() for name in boards},
                          search={"max_age_days": 100000})
    routes = {}
    for name, items in boards.items():
        base = f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs"
        routes[base] = {"jobs": items}
        for item in items:
            routes[f"{base}/{item['id']}"] = {**item, "content": "Python"}
    return Greenhouse(config, FakeClient(routes))


def posting(host, slug, number=8262032):
    row = fixture("greenhouse_jobs.json")["jobs"][0]
    url = f"https://{host}/{slug}/jobs/{number}"
    return {**row, "id": number, "absolute_url": url, "company_name": slug.title()}


def test_conflicting_board_ids_leave_other_postings_available(tmp_path):
    eu = posting("job-boards.eu.greenhouse.io", "europe")
    us = posting("job-boards.greenhouse.io", "states")
    other = posting("job-boards.greenhouse.io", "states", 9200001)
    boards = hosted(tmp_path, {"europe": [eu], "states": [us, other]})
    with Store(tmp_path / "hirejutsu.db") as store:
        result, = fetch_all([boards], store)
        assert not result.error and "conflicting" in result.warning
        assert (result.found, result.added) == (1, 1)
        assert [job.url for job in store.find_jobs()] == [other["absolute_url"]]


def test_reused_id_cannot_retarget_an_application_or_refresh_its_age(tmp_path):
    now = datetime.now(timezone.utc)
    first = posting("job-boards.eu.greenhouse.io", "europe")
    second = posting("job-boards.greenhouse.io", "states")
    with Store(tmp_path / "hirejutsu.db") as store:
        fetch_all([hosted(tmp_path, {"europe": [first]})], store, now=now)
        store.set_status(1, "applied", at=now)
        result, = fetch_all([hosted(tmp_path, {"states": [second]})], store, now=now + timedelta(days=1))
        assert "conflicting" in result.error
        saved = store.get_job(1)
        assert (saved.url, saved.company, saved.status) == (first["absolute_url"], "Europe", "applied")
        assert saved.last_seen == now and saved.closed_at is None
        assert len(store.history(1)) == 1
        refreshed = posting("boards.eu.greenhouse.io", "europe")
        refreshed["title"] = "Senior Accountant"
        updated, = fetch_all([hosted(tmp_path, {"europe": [refreshed]})], store, now=now + timedelta(days=2))
        assert not updated.error and not updated.warning
        assert store.get_job(1).title == "Senior Accountant"


def test_direct_save_rolls_back_a_cross_board_collision(tmp_path):
    reader = source(tmp_path, FakeClient())
    jobs = [reader.to_job(Company("greenhouse", name, name.title()), posting("boards.greenhouse.io", name))
            for name in ("east", "west")]
    with Store(tmp_path / "hirejutsu.db") as store:
        with pytest.raises(HirejutsuError, match="conflicting"):
            store.upsert_jobs(jobs, datetime.now(timezone.utc))
        assert store.find_jobs() == []
