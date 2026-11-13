from datetime import datetime, timezone

import pytest
from fakes import FakeClient, fixture

from hirejutsu.companies import Company
from hirejutsu.config import Config
from hirejutsu.sources.oracle import Oracle

HOST = "jpmc.fa.oraclecloud.com"
API = f"https://{HOST}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
JPMC = Company("oracle", f"{HOST}/CX_1001", "JPMorgan Chase")


def source(tmp_path, client, max_age_days=100000, **settings):
    config = Config({"search": {"max_age_days": max_age_days}, "sources": {"oracle": settings}}, tmp_path)
    return Oracle(config, client)


def board_jobs(tmp_path, answer):
    return source(tmp_path, FakeClient({API: answer})).board_jobs(JPMC)


def test_jobs_are_mapped(tmp_path):
    first, second, _ = board_jobs(tmp_path, fixture("oracle.json"))
    assert first.source == "oracle"
    assert first.external_id == "jpmc.fa.oraclecloud.com:210808774"
    assert first.title == "Software Engineer III - Java AWS"
    assert first.company == "JPMorgan Chase"
    assert first.url == "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210808774"
    assert first.location == "Bengaluru, Karnataka, India"
    assert first.posted_at == datetime(2026, 11, 13, tzinfo=timezone.utc)
    assert first.description == ""
    assert second.title == "Lead Software Engineer - Java Low Latency"


def test_the_newest_jobs_are_asked_for(tmp_path):
    client = FakeClient({API: fixture("oracle.json")})
    source(tmp_path, client).board_jobs(JPMC)
    assert client.calls[0][2] == {
        "onlyData": "true",
        "expand": "requisitionList.secondaryLocations",
        "finder": "findReqs;siteNumber=CX_1001,limit=200,offset=0,sortBy=POSTING_DATES_DESC",
    }


def test_other_locations_follow_the_main_one(tmp_path):
    job = board_jobs(tmp_path, fixture("oracle.json"))[2]
    assert job.location == "Chicago, IL, United States; New York, NY, United States; Jersey City, NJ, United States"


@pytest.mark.parametrize("code, words, remote", [
    ("ORA_REMOTE", "Field", True),
    ("ORA_HYBRID", "Hybrid/Club", False),
    ("ORA_ON_SITE", "On-site with Flexibility", False),
    (None, "", None),
])
def test_remote_jobs_by_their_workplace_type(tmp_path, code, words, remote):
    data = fixture("oracle.json")
    data["items"][0]["requisitionList"][0].update(WorkplaceTypeCode=code, WorkplaceType=words)
    assert board_jobs(tmp_path, data)[0].remote is remote


def test_remote_jobs_by_their_location_when_the_type_is_missing(tmp_path):
    data = fixture("oracle.json")
    data["items"][0]["requisitionList"][0].update(PrimaryLocation="Remote, United States")
    assert board_jobs(tmp_path, data)[0].remote is True
