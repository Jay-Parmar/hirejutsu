from hirejutsu.fill import form_page, posting
from hirejutsu.workday import job_page

LEVER_ID = "9a746e68-0858-4190-9144-54b19a2cbf2c"
ASHBY_ID = "1a7e12f6-efb9-4a72-9137-a3c409689abb"
WORKDAY = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R1"


def test_greenhouse_job_pages_on_every_host():
    for host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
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


def test_a_link_to_the_form_page_stays_as_it_is():
    for link, system in (
        (f"https://jobs.lever.co/acme/{LEVER_ID}/apply", "lever"),
        (f"https://jobs.ashbyhq.com/acme/{ASHBY_ID}/application", "ashby"),
        ("https://job-boards.greenhouse.io/acme/jobs/4012345", "greenhouse"),
        (WORKDAY, "workday"),
    ):
        assert form_page(link, system) == link
