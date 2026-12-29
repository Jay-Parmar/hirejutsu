from fakes import board_config

from hirejutsu.companies import GREENHOUSE_HOSTS
from hirejutsu.fill import form_page, posting, saved_link
from hirejutsu.models import Job
from hirejutsu.workday import job_page

LEVER_ID = "9a746e68-0858-4190-9144-54b19a2cbf2c"
ASHBY_ID = "1a7e12f6-efb9-4a72-9137-a3c409689abb"
WORKDAY = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R1"


def test_greenhouse_job_pages_on_every_host():
    for host in GREENHOUSE_HOSTS:
        assert posting(f"https://{host}/acme/jobs/4012345?gh_src=abc") == ("greenhouse", "4012345")


def test_an_embedded_greenhouse_form_names_the_job_as_its_token():
    assert posting("https://job-boards.greenhouse.io/embed/job_app?for=acme&token=4012345") == ("greenhouse", "4012345")


def test_a_company_page_with_a_greenhouse_job_id():
    assert posting("https://www.acme.com/careers/job?gh_jid=4012345") == ("greenhouse", "4012345")


def test_lever_postings_and_their_apply_page():
    for link in (f"https://jobs.lever.co/acme/{LEVER_ID}", f"jobs.eu.lever.co/acme/{LEVER_ID}/apply?lever-source=x"):
        assert posting(link) == ("lever", LEVER_ID)


def test_ashby_jobs_and_their_application_page():
    for link in (f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}", f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}/application"):
        assert posting(link) == ("ashby", ASHBY_ID)


def test_workday_jobs_are_named_by_their_page():
    assert posting(WORKDAY) == ("workday", job_page(WORKDAY))
    assert posting(WORKDAY.replace("acme.wd5.myworkdayjobs.com", "wd5.myworkdaysite.com/recruiting/acme")) is not None


def test_other_links_are_no_form_hirejutsu_knows():
    for link in (
        "https://www.linkedin.com/jobs/view/123",
        "https://www.acme.com/careers/backend-engineer",
        "https://job-boards.greenhouse.io/acme",
        "https://jobs.lever.co/acme",
        "https://jobs.ashbyhq.com/acme",
    ):
        assert posting(link) is None


def test_lever_and_ashby_forms_have_a_page_of_their_own():
    assert form_page(f"https://jobs.lever.co/acme/{LEVER_ID}?lever-source=x", "lever") == (
        f"https://jobs.lever.co/acme/{LEVER_ID}/apply?lever-source=x"
    )
    assert form_page(f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}/", "ashby") == (
        f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}/application"
    )


def test_a_saved_greenhouse_job_on_the_companys_own_site_opens_on_its_board(tmp_path):
    config = board_config(tmp_path, "greenhouse", {"acme": "Acme"})
    for link in ("https://www.acme.com/careers/4012345", "https://www.acme.com/careers/job?gh_jid=4012345"):
        job = Job("greenhouse", "4012345", "Backend Engineer", "Acme", link)
        assert saved_link(config, job) == "https://job-boards.greenhouse.io/acme/jobs/4012345"


def test_other_saved_jobs_open_on_their_own_link(tmp_path):
    config = board_config(tmp_path, "greenhouse", {"acme": "Acme"})
    for job in (
        Job("greenhouse", "4012345", "Backend Engineer", "Acme", "https://boards.eu.greenhouse.io/acme/jobs/4012345"),
        Job("greenhouse", "4012345", "Backend Engineer", "Globex", "https://www.globex.com/careers/4012345"),
        Job("lever", LEVER_ID, "Backend Engineer", "Acme", f"https://jobs.lever.co/acme/{LEVER_ID}"),
        Job("linkedin", "55", "Backend Engineer", "Acme", "https://www.linkedin.com/jobs/view/55"),
    ):
        assert saved_link(config, job) == job.url


def test_a_link_to_the_form_page_stays_as_it_is():
    for link, system in (
        (f"https://jobs.lever.co/acme/{LEVER_ID}/apply", "lever"),
        (f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}/application", "ashby"),
        ("https://job-boards.greenhouse.io/acme/jobs/4012345", "greenhouse"),
        (WORKDAY, "workday"),
    ):
        assert form_page(link, system) == link


def test_only_a_unique_greenhouse_board_and_matching_id_can_replace_a_company_url(tmp_path):
    config = board_config(tmp_path, "greenhouse", {"acme": "Acme"})
    for link in (
        "https://www.acme.com/careers/?gh_jid=2",
        "https://www.acme.com/careers/1?gh_jid=2",
        "https://www.acme.com/careers/2?gh_jid=1",
        "https://www.acme.com/careers/1?gh_jid=1&gh_jid=2",
        "https://www.acme.com/careers/general",
    ):
        assert saved_link(config, Job("greenhouse", "1", "Engineer", "Acme", link)) == link
    config = board_config(tmp_path, "greenhouse", {"acme": "Acme", "another": "Acme"})
    link = "https://www.acme.com/careers/1"
    assert saved_link(config, Job("greenhouse", "1", "Engineer", "Acme", link)) == link
