import logging

import pytest
import requests
from fakes import FakeClient, fixture, http_error

from hirejutsu.contacts import (
    DUCKDUCKGO_URL, MAX_PUBLIC_PAGES, SITE_PAGES, Finder, Person, company_domain, duckduckgo_search, guesses,
    people_in, post_contacts, published_contacts, search_links, site_contacts,
)
from hirejutsu.models import Job

TAVILY = "https://api.tavily.com/search"
JANE = Person("Jane Doe", "Talent Acquisition Partner", "https://www.linkedin.com/in/jane-doe")


class HeaderClient(FakeClient):
    """FakeClient that also remembers the headers of the last POST."""

    def post_json(self, url, payload, headers=None):
        self.headers = headers
        return super().post_json(url, payload, headers)


def job(description="", **fields):
    values = {"title": "Backend Engineer", "company": "Acme", "url": "https://jobs.lever.co/acme/1"}
    values.update(fields)
    return Job("lever", "1", description=description, **values)


def addresses(contacts):
    return [contact.address for contact in contacts]


def test_addresses_in_the_post_are_stated():
    found = post_contacts(job("Questions? Write to Jane.Doe@acme.com or jobs@acme.com. Apply below."))
    assert [(contact.address, contact.found, contact.confidence) for contact in found] == [
        ("jane.doe@acme.com", "job post", "stated"),
        ("jobs@acme.com", "job post", "stated"),
    ]


def test_spelled_out_addresses_are_found():
    assert addresses(post_contacts(job("Email hiring [at] acme [dot] com or dan(at)acme.io"))) == [
        "hiring@acme.com", "dan@acme.io",
    ]


def test_addresses_for_other_things_are_skipped():
    text = ("no-reply@acme.com privacy@acme.com security@acme.com legal@acme.com abuse@acme.com "
            "support@acme.com accommodations@acme.com jobs@acme.com")
    assert addresses(post_contacts(job(text))) == ["jobs@acme.com"]


def test_each_address_is_listed_once():
    assert addresses(post_contacts(job("jobs@acme.com, or JOBS@acme.com"))) == ["jobs@acme.com"]


def test_a_post_without_addresses_has_no_contacts():
    assert post_contacts(job("Apply on our site.")) == []


def test_a_job_link_on_the_company_site_gives_its_domain():
    assert company_domain(job(url="https://www.acme.com/careers/123")) == "acme.com"


@pytest.mark.parametrize("url", [
    "https://metallurgy.example/jobs", "https://thisismeta.example", "https://me-ta-jobs.example",
    "https://notmeta.example@meta.example", "https://[bad",
])
def test_similar_or_malformed_hosts_do_not_establish_company_identity(url):
    assert company_domain(job(company="Meta", url=url)) == ""


def test_company_name_must_match_in_full():
    assert company_domain(job(company="Acme Robotics", url="https://acme.example/")) == ""


@pytest.mark.parametrize("url", [
    "https://jobs.lever.co/acme/1",
    "https://job-boards.greenhouse.io/acme/jobs/1",
    "https://acme.wd5.myworkdayjobs.com/External/job/1",
    "https://news.ycombinator.com/item?id=1",
])
def test_ats_and_board_links_are_not_the_company_site(url):
    assert company_domain(job(url=url)) == ""


def test_a_board_named_like_the_company_is_still_not_its_site():
    assert company_domain(job(company="Remote", url="https://remoteok.com/remote-jobs/1")) == ""


def test_an_address_in_the_post_gives_the_domain():
    assert company_domain(job("Questions to privacy@careers.acme.co.uk")) == "acme.co.uk"


def test_a_link_in_the_post_gives_the_domain():
    assert company_domain(job("We are Acme (https://acmehq.io/about). Apply below.")) == "acmehq.io"


def test_company_evidence_must_agree_on_one_domain():
    assert company_domain(job("Apply to jobs@acme.net at https://acme.com/jobs")) == ""
    assert company_domain(job("Apply to jobs@acme.com at https://careers.acme.com/jobs")) == "acme.com"


def test_links_and_addresses_elsewhere_are_not_the_company_site():
    text = "Apply at https://acme.notion.site/jobs or https://docs.google.com/forms/1, or mail jane@gmail.com"
    assert company_domain(job(text)) == ""


def test_legal_words_in_the_company_name_are_ignored():
    assert company_domain(job(company="Acme Robotics, Inc.", url="https://acme-robotics.ai/jobs/1")) == "acme-robotics.ai"


def test_very_short_names_are_too_vague_to_match():
    assert company_domain(job(company="X", url="https://x.com/jobs/1")) == ""


def acme_site():
    return FakeClient({
        "https://acme.com/": "<footer>hello@acme.com</footer>",
        "https://acme.com/careers": fixture("company_careers.html"),
        "https://acme.com/contact": "<p>HR questions: hr@acme.com</p>",
    })


def test_hiring_addresses_on_the_company_site_are_kept():
    found = site_contacts(acme_site(), "acme.com")
    assert [(contact.address, contact.found, contact.confidence) for contact in found] == [
        ("careers@acme.com", "https://acme.com/careers", "site"),
        ("jobs@acme.com", "https://acme.com/careers", "site"),
        ("people-ops@eu.acme.com", "https://acme.com/careers", "site"),
        ("hr@acme.com", "https://acme.com/contact", "site"),
    ]


def test_a_few_pages_are_read_and_missing_ones_skipped():
    client = acme_site()
    site_contacts(client, "acme.com")
    assert [call[1] for call in client.calls] == [
        "https://acme.com/", "https://acme.com/careers", "https://acme.com/jobs", "https://acme.com/contact",
    ]


def test_a_site_that_does_not_answer_is_left_quietly(caplog):
    client = FakeClient({"https://acme.com/": requests.ConnectionError("timed out")})
    with caplog.at_level(logging.DEBUG, logger="hirejutsu.contacts"):
        assert site_contacts(client, "acme.com") == []
    assert len(client.calls) == 1
    assert "https://acme.com/" in caplog.text


def test_contacts_come_surest_first_and_once():
    found = Finder(acme_site()).contacts(job("Mail careers@acme.com or Jane@acme.com.", url="https://acme.com/jobs/1"))
    assert [(contact.address, contact.confidence) for contact in found] == [
        ("careers@acme.com", "stated"),
        ("jane@acme.com", "stated"),
        ("jobs@acme.com", "site"),
        ("people-ops@eu.acme.com", "site"),
        ("hr@acme.com", "site"),
    ]


def test_each_company_site_is_read_once_a_run():
    client = acme_site()
    finder = Finder(client)
    finder.contacts(job(url="https://acme.com/jobs/1"))
    finder.contacts(job(url="https://www.acme.com/jobs/2"))
    assert len(client.calls) == len(SITE_PAGES)


def test_no_site_is_read_without_the_company_domain():
    client = FakeClient()
    assert [contact.address for contact in Finder(client).contacts(job("Mail jobs@gmail.com"))] == ["jobs@gmail.com"]
    assert client.calls == []


def test_search_links_look_for_recruiters_at_the_company():
    web, people = search_links("Acme & Co")
    assert web == ("Web search", "https://www.google.com/search?q=%22Acme%20%26%20Co%22%20recruiter%20OR"
                                 "%20%22talent%20acquisition%22%20site%3Alinkedin.com%2Fin")
    assert people == ("LinkedIn people search",
                      "https://www.linkedin.com/search/results/people/?keywords=Acme%20%26%20Co%20recruiter")


def test_recruiters_are_read_from_linkedin_result_titles():
    assert people_in(fixture("tavily_people.json")["results"], "Acme") == [
        Person("Jane Doe", "Talent Acquisition Partner", "https://in.linkedin.com/in/jane-doe-4a1b2c"),
        Person("Jos\u00e9 Mart\u00ednez", "Senior Technical Recruiter at Acme Inc.",
               "https://es.linkedin.com/in/josemartinez"),
    ]


@pytest.mark.parametrize("title", [
    "Jane Doe - Software Engineer - Acme Robotics | LinkedIn",
    "Jane - Recruiter - Acme Robotics | LinkedIn",
    "Jane Doe - Recruiter - Acme Logistics | LinkedIn",
    "Acme Robotics 2026 - Recruiter - Acme Robotics | LinkedIn",
])
def test_titles_need_a_name_and_a_recruiting_role_at_the_company(title):
    assert people_in([{"title": title, "url": "https://www.linkedin.com/in/someone"}], "Acme Robotics Inc") == []


def test_the_same_title_with_a_recruiting_role_is_kept():
    title = "Jane Doe - Recruiter - Acme Robotics | LinkedIn"
    assert len(people_in([{"title": title, "url": "https://www.linkedin.com/in/someone"}], "Acme Robotics Inc")) == 1


def test_a_recruiter_gets_the_usual_address_patterns_as_guesses():
    found = guesses(JANE, "acme.com")
    assert [contact.address for contact in found] == [
        "jane.doe@acme.com", "jane@acme.com", "janedoe@acme.com", "jdoe@acme.com",
    ]
    assert {(contact.found, contact.confidence, contact.name) for contact in found} == {
        ("Jane Doe, Talent Acquisition Partner", "guess", "Jane Doe"),
    }


def test_guesses_use_plain_letters_and_skip_middle_names():
    found = guesses(Person("Mary-Ann K. O'Neil", "Recruiter", ""), "acme.co.uk")
    assert found[0].address == "maryann.oneil@acme.co.uk"
    assert found[3].address == "moneil@acme.co.uk"


def test_accented_names_are_spelled_without_accents():
    assert guesses(Person("Jos\u00e9 Mart\u00ednez", "Recruiter", ""), "acme.es")[0].address == "jose.martinez@acme.es"


def test_no_guesses_without_the_company_domain():
    assert guesses(JANE, "") == []


def searches(client):
    return [call[3] for call in client.calls if call[1] == TAVILY]


def test_recruiters_found_by_search_give_guesses_at_the_company_domain():
    client = HeaderClient({TAVILY: fixture("tavily_people.json")})
    found = Finder(client, "tvly-test").contacts(job(url="https://acme.com/jobs/1"))
    assert client.headers == {"Authorization": "Bearer tvly-test"}
    assert searches(client) == [
        {"query": 'Acme recruiter OR "talent acquisition"', "include_domains": ["linkedin.com"], "max_results": 10},
    ]
    assert [contact.address for contact in found] == [
        "jane.doe@acme.com", "jane@acme.com", "janedoe@acme.com", "jdoe@acme.com",
        "jose.martinez@acme.com", "jose@acme.com", "josemartinez@acme.com", "jmartinez@acme.com",
    ]


def test_at_most_two_recruiters_are_kept():
    results = [{"title": f"{name} Doe - Recruiter - Acme | LinkedIn", "url": f"https://www.linkedin.com/in/{name}"}
               for name in ("Ann", "Bob", "Cat")]
    finder = Finder(FakeClient({TAVILY: {"results": results}}), "tvly-test")
    assert [person.name for person in finder.recruiters("Acme")] == ["Ann Doe", "Bob Doe"]


def test_each_company_is_searched_once_a_run():
    client = FakeClient({TAVILY: fixture("tavily_people.json")})
    finder = Finder(client, "tvly-test")
    finder.contacts(job(url="https://acme.com/jobs/1"))
    finder.contacts(job(url="https://acme.com/jobs/2"))
    assert len(searches(client)) == 1


def test_nothing_is_searched_without_a_key():
    client = FakeClient({TAVILY: fixture("tavily_people.json")})
    assert Finder(client).contacts(job(url="https://acme.com/jobs/1")) == []
    assert searches(client) == []


def test_a_failed_search_is_reported_once_and_not_tried_again(caplog):
    client = FakeClient({TAVILY: http_error(401, TAVILY)})
    finder = Finder(client, "tvly-wrong")
    with caplog.at_level(logging.WARNING, logger="hirejutsu.contacts"):
        finder.contacts(job(url="https://acme.com/jobs/1"))
        finder.contacts(job(company="Initech", url="https://initech.com/jobs/1"))
    assert len(searches(client)) == 1
    assert "HTTP 401" in caplog.text


def site_search(payload):
    return fixture("tavily_site.json") if "official website" in payload["query"] else {"results": []}


def test_the_company_site_is_searched_for_when_the_job_does_not_link_to_it():
    client = FakeClient({TAVILY: site_search, "https://initech.io/careers": "Write to jobs@initech.io"})
    finder = Finder(client, "tvly-test")
    initech = job(company="Initech", url="https://jobs.lever.co/initech/1")
    assert [(contact.address, contact.confidence) for contact in finder.contacts(initech)] == [("jobs@initech.io", "site")]
    finder.contacts(initech)
    assert [query["query"] for query in searches(client)] == [
        "Initech official website", 'Initech recruiter OR "talent acquisition"',
    ]
    assert searches(client)[0] == {"query": "Initech official website", "max_results": 5}


def test_a_job_on_a_shared_careers_site_gives_no_company_domain():
    job = Job("zohorecruit", "1", "Engineer", "Zoho", "https://zoho.zohorecruit.in/jobs/Careers/1")
    assert company_domain(job) == ""


def ddg_page(*results):
    return "<html>" + "".join(f'<a class="result__a" href="{url}">{title}</a>' for title, url in results) + "</html>"


def test_duckduckgo_search_reads_public_results_without_a_key():
    client = FakeClient({DUCKDUCKGO_URL: ddg_page(
        ("Jane <b>Doe</b> - Recruiter - Acme", "//duckduckgo.com/l/?uddg=https%3A%2F%2Facme.com%2Fteam%2Fjane"),
        ("Bad link", "javascript:alert(1)"),
    )})
    assert duckduckgo_search(client, "Acme recruiter") == [
        {"title": "Jane Doe - Recruiter - Acme", "url": "https://acme.com/team/jane", "content": ""},
    ]
    assert client.calls[0][2] == {"q": "Acme recruiter"}


def test_duckduckgo_domain_filter_and_limit():
    client = FakeClient({DUCKDUCKGO_URL: ddg_page(
        ("Wrong company", "https://notlinkedin.com/in/jane"),
        ("Jane Doe - Recruiter - Acme", "https://in.linkedin.com/in/jane"),
        ("Mary Doe - Recruiter - Acme", "https://www.linkedin.com/in/mary"),
    )})
    found = duckduckgo_search(client, "Acme recruiter", include_domains=["linkedin.com"], max_results=1)
    assert len(found) == 1
    assert found[0]["url"] == "https://in.linkedin.com/in/jane"
    assert "site:linkedin.com" in client.calls[0][2]["q"]


@pytest.mark.parametrize("page", ['<form id="challenge-form">Verify</form>', '<div class="anomaly-modal">Blocked</div>'])
def test_duckduckgo_challenges_are_reported_once_without_retry(page):
    client = FakeClient({DUCKDUCKGO_URL: page})
    finder = Finder(client, search_provider="duckduckgo", include_guesses=False)
    assert finder.recruiters("Acme") == []
    assert finder.recruiters("Other company") == []
    assert len(client.calls) == 1
    assert len(finder.warnings) == 1
    assert "human verification" in finder.warnings[0]


def test_duckduckgo_distinguishes_no_results_from_an_unrecognized_page():
    assert duckduckgo_search(FakeClient({DUCKDUCKGO_URL: "No results found"}), "Acme") == []
    with pytest.raises(requests.RequestException, match="unrecognized"):
        duckduckgo_search(FakeClient({DUCKDUCKGO_URL: "<html>Some new format</html>"}), "Acme")


def test_keyless_searches_are_cached():
    client = FakeClient({DUCKDUCKGO_URL: ddg_page(("Jane Doe - Recruiter - Acme", "https://linkedin.com/in/jane"))})
    finder = Finder(client, search_provider="duckduckgo", include_guesses=False)
    assert finder.recruiters("Acme") == [Person("Jane Doe", "Recruiter", "https://linkedin.com/in/jane")]
    assert finder.recruiters("Acme") == finder.recruiters("Acme")
    assert len(client.calls) == 1


def test_none_provider_still_reads_known_company_sites():
    client = FakeClient({"https://acme.com/careers": "Apply: careers@acme.com"})
    finder = Finder(client, search_provider="none", include_guesses=False)
    assert addresses(finder.contacts(job(url="https://acme.com/jobs/1"))) == ["careers@acme.com"]
    assert not finder.warnings


def test_published_emails_require_hiring_context_and_keep_source_and_name():
    page = ("<p>Acme's Talent Acquisition Partner Jane Doe: Jane.Doe@acme.com</p>"
            "<p>Software engineer: dev@acme.com</p>"
            "<p>Recruiting support: privacy@acme.com</p>"
            "<p>Other Recruiter: recruiter@globex.com</p>"
            "<p>Hiring: Jane.Doe@acme.com</p>")
    found = published_contacts(page, "https://acme.com/careers/team", "Acme", "acme.com", [JANE])
    assert [(contact.address, contact.found, contact.confidence, contact.name) for contact in found] == [
        ("jane.doe@acme.com", "https://acme.com/careers/team", "site", "Jane Doe"),
    ]


@pytest.mark.parametrize("label", ["For job opportunities", "Careers", "Current vacancies"])
def test_public_job_opportunity_contacts_do_not_require_hr_in_the_address(label):
    page = (f"<p>{label}: future@acme.test</p>"
            "<p>For sales and business opportunities: sales@acme.test</p>")
    found = published_contacts(page, "https://acme.test/contactus", "Acme", "acme.test")
    assert [(contact.address, contact.found, contact.confidence) for contact in found] == [
        ("future@acme.test", "https://acme.test/contactus", "site"),
    ]


def test_public_mode_checks_the_purpose_of_each_job_post_contact():
    listing = job("Report recruiting fraud to careers@acme.test. For accommodations, email hr@acme.test.\n"
                  "Send your résumé to jane@acme.test. Jane's manager is ben@acme.test.\n"
                  "Recruitment: info@acme.test, sales@acme.test. Apply to hr@outside.test.")
    finder = Finder(FakeClient(), search_provider="none", include_guesses=False)
    assert [(contact.address, contact.confidence) for contact in finder.contacts(listing)] == [
        ("jane@acme.test", "stated"),
    ]


def test_configured_site_wins_over_a_similarly_named_domain_in_a_post():
    finder = Finder(FakeClient(), search_provider="none", include_guesses=False)
    finder.domains["acme"] = "acme.test"
    found = finder.contacts(job("Apply to hr@acme-agency.test or send a CV to talent@acme.test."))
    assert addresses(found) == ["talent@acme.test"]


def test_published_contact_rejects_non_application_instructions():
    page = "<p>Do not email applications to jobs@acme.test</p><p>Recruiter: Jane [at] acme [dot] test</p>"
    assert addresses(published_contacts(page, "https://acme.test/jobs", "Acme", "acme.test")) == [
        "jane@acme.test",
    ]


def test_named_mailto_and_obfuscated_addresses_are_public_evidence():
    page = ('<p>Jane Doe, Recruiter <a href="mailto:jane%2Edoe@acme.com?subject=hello">Email Jane</a></p>'
            '<p>For hiring: hiring [at] acme [dot] com</p>')
    assert addresses(published_contacts(page, "https://acme.com/team", "Acme", "acme.com", [JANE])) == [
        "jane.doe@acme.com", "hiring@acme.com",
    ]


def test_external_pages_need_company_context_near_each_email():
    page = ("<p>Acme recruiting: jane.doe@acme.com</p><p>Engineering: dev@acme.com</p>"
            "<p>Privacy: privacy@acme.com</p><p>Recruiter at Other: bob@acme.com</p>")
    assert addresses(published_contacts(page, "https://example.org/people", "Acme", "acme.com")) == [
        "jane.doe@acme.com",
    ]


def test_public_mode_follows_nested_careers_links_and_never_guesses():
    client = FakeClient({
        "https://acme.com/": '<a href="/company/careers">Join Acme</a>',
        "https://acme.com/company/careers": "<p>Talent recruiter Jane Doe: jane.doe@acme.com</p>",
        TAVILY: fixture("tavily_people.json"),
    })
    finder = Finder(client, "tvly-test", include_guesses=False, max_people=20)
    found = finder.contacts(job(url="https://acme.com/jobs/1"))
    assert addresses(found) == ["jane.doe@acme.com"]
    assert found[0].found == "https://acme.com/company/careers"
    assert found[0].name == "Jane Doe"
    assert all(contact.confidence != "guess" for contact in found)
    before = len(client.calls)
    finder.contacts(job(url="https://acme.com/jobs/2"))
    assert len(client.calls) == before


def test_public_mode_reads_relevant_search_pages_and_retains_each_recruiter():
    people = [{"title": f"{name} Doe - Recruiter - Acme | LinkedIn", "url": f"https://linkedin.com/in/{name}"}
              for name in ("Jane", "Ann", "Bob")]
    def search(payload):
        if "email" in payload["query"]:
            return {"results": [
                {"url": "https://example.org/acme", "title": "Acme recruiter contacts"},
                {"url": "https://example.org/globex", "title": "Globex recruiter contacts"},
            ]}
        return {"results": people}
    client = FakeClient({
        TAVILY: search,
        "https://example.org/acme": ("<p>Acme Recruiter Jane Doe jane.doe@acme.com</p>"
                                     "<p>Acme Talent Ann Doe ann.doe@acme.com</p>"
                                     "<p>Acme Recruiter Bob Doe bob.doe@acme.com</p>"),
    })
    finder = Finder(client, "tvly-test", include_guesses=False, max_people=20)
    assert addresses(finder.contacts(job(url="https://acme.com/jobs/1"))) == [
        "jane.doe@acme.com", "ann.doe@acme.com", "bob.doe@acme.com",
    ]
    assert len(finder.recruiters("Acme")) == 3
    assert not any(call[1] == "https://example.org/globex" for call in client.calls)


def test_failed_public_pages_warn_and_connection_failures_skip_other_pages_on_that_host():
    client = FakeClient({"https://acme.com/": requests.ConnectionError("unavailable")})
    finder = Finder(client, search_provider="none", include_guesses=False)
    assert finder.contacts(job(url="https://acme.com/jobs/1")) == []
    assert len(client.calls) == 1
    assert len(finder.warnings) == 1
    assert "Could not verify recruiting contacts" in finder.warnings[0]


def test_public_lookup_is_bounded_and_reports_incomplete_coverage():
    finder = Finder(FakeClient(), search_provider="none", include_guesses=False)
    for index in range(MAX_PUBLIC_PAGES + 3):
        finder.read_page(f"https://acme.com/careers/{index}", "Acme")
    assert len(finder.client.calls) == MAX_PUBLIC_PAGES
    assert any("page limit" in warning for warning in finder.warnings)


def test_public_site_challenges_are_left_for_humans():
    client = FakeClient({"https://acme.com/": '<title>Just a moment</title><script src="cf-chl-widget"></script>'})
    finder = Finder(client, search_provider="none", include_guesses=False)
    assert finder.contacts(job(url="https://acme.com/jobs/1")) == []
    assert any("human verification" in warning for warning in finder.warnings)
