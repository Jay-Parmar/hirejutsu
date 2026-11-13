"""What the Your details screen gets and saves: applicant.yaml, for application forms and recruiter emails."""

import pytest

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
    work, education = client.get("/api/details")["lists"]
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
    assert [part["entries"] for part in data["lists"]] == [[], []]
    assert not (tmp_path / "applicant.yaml").exists()


def test_details_hirejutsu_can_not_use_say_why(home, client):
    (home / "applicant.yaml").write_text("work:\n  - {title: X, company: Y, salary: 10}\n", encoding="utf-8")
    response = client.send("GET", "/api/details")
    assert (response.status, response.json) == (
        400, {"error": f"Unknown setting 'salary' under 'work' in {home / 'applicant.yaml'}"}
    )
