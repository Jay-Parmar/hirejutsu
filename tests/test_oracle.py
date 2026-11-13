import re
from datetime import datetime, timedelta, timezone

import pytest
from fakes import FakeClient, board_config, fixture

from hirejutsu.alerts import load_settings
from hirejutsu.app import App
from hirejutsu.cli import main
from hirejutsu.companies import Company, builtin, detect, find_boards
from hirejutsu.config import Config
from hirejutsu.contacts import company_domain
from hirejutsu.direct import careers_page
from hirejutsu.models import Job
from hirejutsu.outreach import OUTREACH_DEFAULTS
from hirejutsu.sources.oracle import Oracle
from hirejutsu.store import Store

HOST = "jpmc.fa.oraclecloud.com"
API = f"https://{HOST}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
DETAILS = f"https://{HOST}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
JPMC = Company("oracle", f"{HOST}/CX_1001", "JPMorgan Chase")


def source(tmp_path, client, max_age_days=100000, **settings):
    config = board_config(
        tmp_path, "oracle", {JPMC.slug: JPMC.name},
        search={"max_age_days": max_age_days}, sources={"oracle": settings},
    )
    return Oracle(config, client)


def board_jobs(tmp_path, answer):
    return source(tmp_path, FakeClient({API: answer})).board_jobs(JPMC)


def posting(tmp_path, **texts):
    """The job read from a posting with the given texts."""
    data = fixture("oracle_job.json")
    data["items"][0].update(texts)
    listed = Job("oracle", f"{HOST}:210808774", "Software Engineer III", "JPMorgan Chase", "https://x")
    return source(tmp_path, FakeClient({DETAILS: data})).job_details(JPMC, listed)


def offset(params):
    return int(re.search(r"offset=(\d+)", params["finder"])[1])


def pages(posted: list[str], total: int):
    """A fake job list of total jobs, where posted[n] is the PostedDate of every job on page n."""
    item = fixture("oracle.json")["items"][0]["requisitionList"][0]

    def answer(params):
        start = offset(params)
        ids = range(start, min(start + 200, total))
        jobs = [{**item, "Id": str(n), "PostedDate": posted[start // 200]} for n in ids]
        return {"items": [{"TotalJobsCount": total, "requisitionList": jobs}]}

    return answer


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


def test_big_boards_are_read_a_page_at_a_time(tmp_path):
    client = FakeClient({API: pages(["2026-11-13", "2026-11-12", "2026-11-11"], 450)})
    jobs = source(tmp_path, client).board_jobs(JPMC)
    assert [offset(call[2]) for call in client.calls] == [0, 200, 400]
    assert len(jobs) == 450
    assert jobs[-1].external_id == "jpmc.fa.oraclecloud.com:449"


def test_paging_stops_at_old_jobs(tmp_path):
    today = datetime.now(timezone.utc).date()
    recent, old = str(today), str(today - timedelta(days=30))
    client = FakeClient({API: pages([recent, old, old], 600)})
    jobs = source(tmp_path, client, max_age_days=14).board_jobs(JPMC)
    assert [offset(call[2]) for call in client.calls] == [0, 200]
    assert len(jobs) == 400


def test_paging_stops_after_max_pages(tmp_path):
    client = FakeClient({API: pages(["2026-11-13"] * 10, 2000)})
    assert len(source(tmp_path, client).board_jobs(JPMC)) == 1000
    assert len(source(tmp_path, client, max_pages=2).board_jobs(JPMC)) == 400


def test_big_boards_are_not_read_in_full():
    assert not Oracle.complete


def test_details_complete_the_job(tmp_path):
    listed = Job("oracle", f"{HOST}:210808774", "Software Engineer III", "JPMorgan Chase", "https://x", "India")
    client = FakeClient({DETAILS: fixture("oracle_job.json")})
    job = source(tmp_path, client).job_details(JPMC, listed)
    assert client.calls[0][2] == {
        "onlyData": "true", "expand": "all", "finder": 'ById;Id="210808774",siteNumber=CX_1001',
    }
    assert job.title == "Software Engineer III - Java AWS"
    assert job.description.startswith("We have an exciting and rewarding opportunity for you to take your software")
    assert "Required qualifications, capabilities, and skills\n- Formal training or certification" in job.description
    assert job.location == "Bengaluru, Karnataka, India"
    assert job.remote is None
    assert job.posted_at == datetime(2026, 11, 13, 4, 24, 43, tzinfo=timezone.utc)
    assert job.employment_type == "Full time"
    assert job.department == "Software Engineering"
    assert (job.external_id, job.url) == (listed.external_id, listed.url)


def test_responsibilities_and_qualifications_follow_the_description(tmp_path):
    job = posting(
        tmp_path,
        ExternalDescriptionStr="<p>Join the payments team.</p>",
        ExternalResponsibilitiesStr="<ul><li>Build services in Java</li></ul>",
        ExternalQualificationsStr="<ul><li>3+ years with Java</li></ul>",
    )
    assert job.description == (
        "Join the payments team.\nResponsibilities\n- Build services in Java\nQualifications\n- 3+ years with Java"
    )


def test_a_text_repeated_in_every_part_is_kept_once(tmp_path):
    text = "<p>We are looking for a cloud engineer.</p>"
    job = posting(
        tmp_path, ExternalDescriptionStr=text, ExternalResponsibilitiesStr=text, ExternalQualificationsStr=text,
    )
    assert job.description == "We are looking for a cloud engineer."


def test_the_office_town_follows_a_location_that_leaves_it_out(tmp_path):
    assert posting(tmp_path, PrimaryLocation="India").location == "India; Bengaluru"
    assert posting(tmp_path, PrimaryLocation="BENGALURU, KARNATAKA, India").location == "BENGALURU, KARNATAKA, India"


def test_an_office_abroad_is_not_where_the_job_is(tmp_path):
    job = posting(tmp_path, PrimaryLocation="India", workLocation=[{"TownOrCity": "Paris", "Country": "FR"}])
    assert job.location == "India"


def test_probe_asks_only_for_the_count(tmp_path):
    data = fixture("oracle.json")
    data["items"][0]["TotalJobsCount"] = 6997
    client = FakeClient({API: data})
    assert source(tmp_path, client).probe(JPMC) == (6997, "")
    assert [call[2]["finder"] for call in client.calls] == [
        "findReqs;siteNumber=CX_1001,limit=1,offset=0,sortBy=POSTING_DATES_DESC",
    ]


def test_fetch_reads_the_boards_in_the_company_list(tmp_path):
    client = FakeClient({API: fixture("oracle.json"), DETAILS: fixture("oracle_job.json")})
    jobs = source(tmp_path, client).fetch()
    assert [job.external_id.partition(":")[2] for job in jobs] == ["210808774", "210808811", "210753463"]
    assert all(job.description for job in jobs)


def test_oracle_jobs_get_alerts_and_recruiter_emails(tmp_path):
    assert "oracle" in load_settings(Config({}, tmp_path))["sources"]
    assert "oracle" in OUTREACH_DEFAULTS["sources"]


def test_the_oracle_cloud_is_not_the_company_site():
    url = "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/jobsearch/job/1"
    assert company_domain(Job("oracle", "1", "Engineer", "Oracle", url)) == ""


def test_builtin_boards_name_a_host_and_a_site():
    boards = [company for company in builtin() if company.ats == "oracle"]
    assert JPMC in boards
    for board in boards:
        assert detect(careers_page(board)) == ("oracle", board.slug)


@pytest.mark.parametrize("board, page", [
    (JPMC.slug, "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001"),
    (
        "enterpriseplatform.dell.com/careers",
        "https://enterpriseplatform.dell.com/hcmUI/CandidateExperience/en/sites/careers",
    ),
])
def test_careers_pages_follow_the_board_name(board, page):
    assert careers_page(Company("oracle", board)) == page
    assert detect(page) == ("oracle", board)


@pytest.mark.parametrize("url", [
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210808774",
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/jobs?keyword=java&mode=location",
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/fr-CA/sites/CX_1001/requisitions/preview/210808774",
    "jpmc.fa.oraclecloud.com/hcmui/candidateexperience/en/sites/CX_1001/",
])
def test_careers_links_name_the_board(url):
    assert detect(url) == ("oracle", JPMC.slug)


def test_a_site_can_have_a_name_of_its_own():
    url = "https://eofe.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/BNY-Careers/jobs"
    assert detect(url) == ("oracle", "eofe.fa.us2.oraclecloud.com/BNY-Careers")


def test_a_link_without_a_site_names_no_board():
    assert detect("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/") is None


def test_boards_are_found_in_job_posts():
    text = "Apply at https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210808774."
    assert find_boards(text) == {("oracle", JPMC.slug)}


def test_a_board_is_added_from_a_job_link(tmp_path, monkeypatch, capsys):
    client = FakeClient({API: fixture("oracle.json")})
    monkeypatch.setattr(App, "client", property(lambda app: client))
    url = "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210808774"
    assert main(["--home", str(tmp_path), "companies", "add", url, "--name", "JPMorgan Chase"]) == 0
    assert "Added JPMorgan Chase (oracle:jpmc.fa.oraclecloud.com/cx_1001) with 3 open jobs" in capsys.readouterr().out


def test_discover_adds_a_board_linked_from_a_saved_job(tmp_path, monkeypatch, capsys):
    link = "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/42"
    job = Job("linkedin", "1", "Engineer", "Acme", "https://example.com/1", description=f"Apply at {link}")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([job], datetime(2026, 11, 13, tzinfo=timezone.utc))
    client = FakeClient({API.replace(HOST, "acme.fa.us2.oraclecloud.com"): fixture("oracle.json")})
    monkeypatch.setattr(App, "client", property(lambda app: client))
    assert main(["--home", str(tmp_path), "companies", "discover"]) == 0
    assert "Acme (oracle:acme.fa.us2.oraclecloud.com/cx_1), 3 open jobs" in capsys.readouterr().out
