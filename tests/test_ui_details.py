"""What the Your details screen gets and saves: applicant.yaml, for application forms and recruiter emails."""

import queue

import pytest
import yaml

from hirejutsu.applicant import found_in_resume, starter_text, template
from hirejutsu.ui.api import details
from uiclient import AppClient

DETAILS = """\
# Mine
first_name: Asha
last_name: Rao
email: asha@example.com
phone: 9876543210
phone_code: "+91"
links: {github: https://github.com/asha, blog: https://asha.dev}
work:
  - {title: Backend Engineer, company: Acme, start: 2021-04}
  - {title: Developer, company: Globex, start: 2018-07, end: 2021-03}
education:
  - {school: Pune University, degree: B.E.}
answers: {notice_period: 30 days, needs_sponsorship: no}
"""
RESUME = "Priya Sharma\npriya@example.com | +91 98765 43210\nlinkedin.com/in/priya-sharma\n"


@pytest.fixture
def home(tmp_path):
    (tmp_path / "applicant.yaml").write_text(DETAILS, encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(home):
    with AppClient(home) as client:
        yield client


def fields(data: dict) -> dict:
    """The fields of every group, by key."""
    return {field["key"]: field for group in data["groups"] for field in group["fields"]}


def test_your_details_come_in_groups_with_their_values(home, client):
    data = client.get("/api/details")
    assert (data["file"], data["new"], data["found"]) == (str(home / "applicant.yaml"), False, {})
    assert [group["name"] for group in data["groups"]] == ["You", "Address", "Links", "Answers to common questions"]
    found = fields(data)
    assert found["phone"] == {"key": "phone", "label": "Phone", "kind": "text", "hint": "Without the country code.",
                              "value": "9876543210"}
    keys = ("first_name", "phone_code", "address.city", "links.github", "answers.needs_sponsorship")
    assert [found[key]["value"] for key in keys] == ["Asha", "+91", "", "https://github.com/asha", "No"]
    # A key the screen doesn't name shows too.
    assert (found["links.blog"]["label"], found["links.blog"]["value"]) == ("Blog", "https://asha.dev")


def test_jobs_and_schools_come_as_lists(client):
    work, education, answers = client.get("/api/details")["lists"]
    assert answers["key"] == "confirmed_answers"
    assert (work["key"], work["name"], work["add"]) == ("work", "Jobs", "Add a job")
    assert work["hint"] == "Newest first. Dates as YYYY-MM, leave end empty for your current job."
    assert [field["key"] for field in work["fields"]] == ["title", "company", "location", "start", "end",
                                                         "description"]
    assert work["entries"][1] == {"title": "Developer", "company": "Globex", "location": "", "start": "2018-07",
                                  "end": "2021-03", "description": ""}
    assert education["entries"] == [{"school": "Pune University", "degree": "B.E.", "field_of_study": "", "start": "",
                                     "end": "", "grade": ""}]


def test_new_details_start_from_the_starter_file_with_what_the_resume_gives(tmp_path):
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    with AppClient(tmp_path) as client:
        data = client.get("/api/details")
    assert data["new"] is True
    assert data["found"] == {"first_name": "Priya", "last_name": "Sharma", "email": "priya@example.com",
                             "phone": "9876543210", "phone_code": "+91",
                             "links.linkedin": "https://www.linkedin.com/in/priya-sharma"}
    found = fields(data)
    assert [found[key]["value"] for key in ("first_name", "phone_code", "address.country")] == ["", "+91", "India"]
    assert [part["entries"] for part in data["lists"]] == [[], [], []]
    assert not (tmp_path / "applicant.yaml").exists()


def test_details_hirejutsu_can_not_use_say_why(home, client):
    (home / "applicant.yaml").write_text("work:\n  - {title: X, company: Y, salary: 10}\n", encoding="utf-8")
    response = client.send("GET", "/api/details")
    assert (response.status, response.json) == (
        400, {"error": f"Unknown setting 'salary' under 'work' in {home / 'applicant.yaml'}"}
    )


def saved(home) -> str:
    return (home / "applicant.yaml").read_text(encoding="utf-8")


def test_saving_changes_only_the_lines_of_the_details_that_changed(home, client):
    answer = client.post("/api/details", {"values": {
        "first_name": "Asha", "email": " asha.rao@example.com ", "address.city": "Pune",
        "links.linkedin": "https://www.linkedin.com/in/asha", "answers.notice_period": "60 days",
    }})
    assert answer == {"saved": ["email", "address.city", "links.linkedin", "answers.notice_period"]}
    expected = DETAILS.replace("email: asha@example.com", "email: asha.rao@example.com")
    expected = expected.replace("blog: https://asha.dev}",
                                "blog: https://asha.dev, linkedin: https://www.linkedin.com/in/asha}")
    # A mapping on one line is written again whole, with no as false.
    expected = expected.replace("30 days, needs_sponsorship: no}", "60 days, needs_sponsorship: false}")
    assert saved(home) == expected + "\naddress:\n  city: Pune\n"


def test_an_emptied_detail_is_written_empty(home, client):
    client.post("/api/details", {"values": {"last_name": " ", "phone": ""}})
    assert saved(home) == DETAILS.replace("last_name: Rao\n", "last_name:\n").replace("phone: 9876543210\n", "phone:\n")


def test_new_details_are_written_into_the_starter_file(tmp_path):
    with AppClient(tmp_path) as client:
        assert client.post("/api/details", {"values": {"first_name": "Priya", "phone_code": "+91"}}) == {
            "saved": ["first_name"],
        }
    assert saved(tmp_path) == template().replace("first_name:\n", "first_name: Priya\n")


def test_new_details_with_nothing_in_them_write_no_file(tmp_path):
    with AppClient(tmp_path) as client:
        assert client.post("/api/details", {"values": {"first_name": "", "address.country": "India"}}) == {"saved": []}
    assert not (tmp_path / "applicant.yaml").exists()


def test_wrong_details_come_back_with_what_is_wrong_and_nothing_is_saved(home, client):
    answer = client.post("/api/details", {"values": {
        "email": "asha at example", "phone": "+91 98765", "phone_code": "India", "links.github": "github.com/asha",
        "first_name": "Asha R",
    }})
    assert answer == {"errors": {
        "email": "Enter an email address, like asha@example.com",
        "phone": "Use digits, spaces and dashes, without the country code",
        "phone_code": "Enter a country code, like +91",
        "links.github": "Start the link with https://",
    }}
    assert saved(home) == DETAILS


def test_only_the_details_of_the_screen_are_taken(client):
    for body, error in (({"values": {"salary": "10"}}, "Unknown detail salary"),
                        ({"values": {"work.title": "X"}}, "Unknown detail work.title"),
                        ({"values": {"first_name": 5}}, "Send your details as text"),
                        ({}, "Send your details as text")):
        response = client.send("POST", "/api/details", body)
        assert (response.status, response.json) == (400, {"error": error})
    assert client.post("/api/details", {"values": {"answers.years_of_python": "6"}}) == {
        "saved": ["answers.years_of_python"],
    }


def test_jobs_and_schools_are_saved_whole_when_they_changed(home, client):
    jobs = [
        {"title": "Senior Backend Engineer", "company": "Acme", "location": "Pune", "start": "2021-04", "end": "",
         "description": "Built the payments API.\nLed a team of 3."},
        {"title": "Developer", "company": "Globex", "start": "2018-07", "end": "2021-03"},
        {"title": "", "company": " "},
    ]
    assert client.post("/api/details", {"values": {}, "work": jobs}) == {"saved": ["work"]}
    text = saved(home)
    assert yaml.safe_load(text)["work"] == [
        {"title": "Senior Backend Engineer", "company": "Acme", "location": "Pune", "start": "2021-04", "end": None,
         "description": "Built the payments API.\nLed a team of 3."},
        {"title": "Developer", "company": "Globex", "location": None, "start": "2018-07", "end": "2021-03",
         "description": None},
    ]
    before, after = DETAILS.split("work:\n")
    assert text.startswith(before) and text.endswith(after[after.index("education:"):])


def test_jobs_and_schools_as_they_were_are_not_written(home, client):
    work, education, answers = client.get("/api/details")["lists"]
    body = {"values": {}, "work": work["entries"], "education": education["entries"],
            "confirmed_answers": answers["entries"]}
    assert client.post("/api/details", body) == {"saved": []}
    assert saved(home) == DETAILS


def test_a_job_or_school_without_what_it_needs_comes_back_with_what_is_wrong(home, client):
    answer = client.post("/api/details", {"values": {}, "work": [{}, {"title": "Developer", "start": "July 2018"}],
                                          "education": [{"degree": "B.E.", "end": "2018"}]})
    assert answer == {"errors": {
        "work.1.company": "Add the company",
        "work.1.start": "Use the year, or the year and month like 2021-04",
        "education.0.school": "Add the school",
    }}
    assert saved(home) == DETAILS


def test_jobs_and_schools_come_as_lists_of_text(client):
    for body, error in (({"values": {}, "work": {"title": "X"}}, "Send work as a list"),
                        ({"values": {}, "education": [{"school": 5}]},
                         "Send each entry of education as text, with the keys of the screen"),
                        ({"values": {}, "work": [{"salary": "10"}]},
                         "Send each entry of work as text, with the keys of the screen")):
        response = client.send("POST", "/api/details", body)
        assert (response.status, response.json) == (400, {"error": error})


def test_the_first_job_takes_the_place_of_the_empty_one_in_the_starter_file(tmp_path):
    with AppClient(tmp_path) as client:
        client.post("/api/details", {"values": {}, "work": [{"title": "Developer", "company": "Globex"}]})
    text = saved(tmp_path)
    job = "  - title: Developer\n    company: Globex\n    location:\n    start:\n    end:\n    description:\n"
    assert f"work:\n{job}" in text
    assert text.count("- title:") == 1


def test_open_applicant_yaml_opens_it_in_your_editor(home, client, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(details, "edit_file", opened.put)
    assert client.post("/api/details/open") == {}
    assert opened.get(timeout=10) == home / "applicant.yaml"
    assert saved(home) == DETAILS


def test_open_applicant_yaml_starts_it_from_your_resume_as_applicant_edit_does(tmp_path, monkeypatch):
    opened = queue.Queue()
    monkeypatch.setattr(details, "edit_file", opened.put)
    (tmp_path / "resume.txt").write_text(RESUME, encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    with AppClient(tmp_path) as client:
        client.post("/api/details/open")
    assert opened.get(timeout=10) == tmp_path / "applicant.yaml"
    assert saved(tmp_path) == starter_text(found_in_resume(RESUME))


def test_confirmed_answers_validate_scope_and_round_trip(client):
    fact = {"board": "https://jobs.lever.co/acme", "question": "Are you authorized to work in India?",
            "answer": "Yes", "country": "India", "confirmed_on": "2025-01-31"}
    assert client.post("/api/details", {"values": {}, "confirmed_answers": [fact]}) == {
        "saved": ["confirmed_answers"],
    }
    for key, value in (("board", "Acme"), ("country", "Canada"), ("confirmed_on", "2025-02-30")):
        body = {"values": {}, "confirmed_answers": [{**fact, key: value}]}
        assert f"confirmed_answers.0.{key}" in client.post("/api/details", body)["errors"]
    body = {"values": {}, "confirmed_answers": [fact, {**fact, "answer": "No"}]}
    assert "confirmed_answers.1.question" in client.post("/api/details", body)["errors"]
    assert client.get("/api/details")["lists"][-1]["entries"] == [fact]
