from datetime import datetime, timezone

from fakes import FakeClient, board_config, fixture

from hirejutsu.companies import Company
from hirejutsu.sources.zohorecruit import ZohoRecruit

FEED = "https://careers.zohorecruit.in/jobs/Careers/rss"


def jobs(tmp_path, feed, name="Zoho"):
    config = board_config(tmp_path, "zohorecruit", {"careers.zohorecruit.in": "Zoho"}, search={"max_age_days": 100000})
    source = ZohoRecruit(config, FakeClient({FEED: feed}))
    return source.board_jobs(Company("zohorecruit", "careers.zohorecruit.in", name))


def test_items_are_mapped(tmp_path):
    first, second = jobs(tmp_path, fixture("zohorecruit.xml"))
    assert first.source == "zohorecruit"
    assert first.external_id == "193779000024446019"
    assert first.title == "Software Developers"
    assert first.company == "Zoho"
    assert first.url == "https://careers.zohocorp.com/jobs/Careers/193779000024446019/Software-Developers"
    assert first.location == "Tamil Nadu Tamil Nadu India"
    assert first.remote is None
    assert first.department == "Technology"
    assert first.posted_at == datetime(2022, 6, 24, 6, 30, tzinfo=timezone.utc)
    assert second.title == "Content/Technical Writers"


def test_description_is_the_job_text_alone(tmp_path):
    job = jobs(tmp_path, fixture("zohorecruit.xml"))[0]
    assert job.description.startswith("- Design and develop high-volume, low-latency applications")
    assert job.description.endswith("in Chennai, Salem, Coimbatore, Tirunelveli, and Madurai.")


def test_company_name_from_the_feed(tmp_path):
    assert jobs(tmp_path, fixture("zohorecruit.xml"), name="")[0].company == "Zoho Corporation"


def test_fetch_reads_the_boards_in_the_company_list(tmp_path):
    config = board_config(tmp_path, "zohorecruit", {"careers.zohorecruit.in": "Zoho"}, search={"max_age_days": 100000})
    found = ZohoRecruit(config, FakeClient({FEED: fixture("zohorecruit.xml")})).fetch()
    assert [job.external_id for job in found] == ["193779000024446019", "193779000024445965"]


def test_the_feed_may_leave_jobs_out():
    assert not ZohoRecruit.complete
