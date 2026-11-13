from dataclasses import replace

from fakes import FakePage
from hirejutsu.applicant import Applicant, Position, School
from hirejutsu.fill import fill_form
from hirejutsu.forms import Field

DETAILS = Applicant(
    first_name="Asha",
    last_name="Rao",
    email="asha@example.com",
    phone="9876543210",
    phone_code="+91",
    address={"line1": "12 MG Road", "city": "Pune", "state": "Maharashtra", "postal_code": "411001", "country": "India"},
    links={"linkedin": "https://www.linkedin.com/in/asha", "github": "https://github.com/asha"},
    work=[
        Position("Backend Engineer", "Acme", "Pune", "2021-04", "", "Built the payments API."),
        Position("Developer", "Globex", "Mumbai", "2018-07", "2021-03"),
    ],
    education=[School("Pune University", "B.E.", "Computer Engineering", "2014", "2018", "8.1")],
    answers={"how_did_you_hear": "LinkedIn", "notice_period": "30 days"},
)


def greenhouse():
    """The first fields of a Greenhouse form, where the phone number has a box for its country."""
    return [
        Field(1, ("first_name",), "First Name", required=True),
        Field(2, ("last_name",), "Last Name", required=True),
        Field(3, ("preferred_name",), "Preferred First Name"),
        Field(4, ("email",), "Email", required=True),
        Field(5, ("country",), "Country", "select"),
        Field(6, ("phone",), "Phone"),
    ]


def lever():
    """The first fields of a Lever form, which asks for your whole name in one box."""
    return [
        Field(1, ("name",), "Full name", required=True),
        Field(2, ("email",), "Email", required=True),
        Field(3, ("phone",), "Phone", required=True),
    ]


def ashby():
    """The first fields of an Ashby form, whose phone box has a generated id."""
    return [
        Field(1, ("_systemfield_name",), "Name", required=True),
        Field(2, ("_systemfield_email",), "Email", required=True),
        Field(3, ("79139fdf-4c14-44c1-b7b1-925b94ed8bda",), "Phone Number", required=True),
    ]


def values(page) -> dict:
    return {item.label: item.value for item in page.fields()}


def test_greenhouse_gets_your_name_email_and_the_phone_country_on_its_own():
    page = FakePage(greenhouse())
    report = fill_form(page, "greenhouse", DETAILS)
    assert values(page) == {
        "First Name": "Asha", "Last Name": "Rao", "Preferred First Name": "", "Email": "asha@example.com",
        "Country": "India", "Phone": "9876543210",
    }
    assert report.step == "Greenhouse form"
    assert [item.label for item in report.left] == ["Preferred First Name"]


def test_lever_gets_your_whole_name_and_the_phone_with_its_country_code():
    page = FakePage(lever())
    fill_form(page, "lever", DETAILS)
    assert values(page) == {"Full name": "Asha Rao", "Email": "asha@example.com", "Phone": "+91 9876543210"}


def test_ashby_fields_are_found_by_their_label_too():
    page = FakePage(ashby())
    report = fill_form(page, "ashby", DETAILS)
    assert values(page) == {"Name": "Asha Rao", "Email": "asha@example.com", "Phone Number": "+91 9876543210"}
    assert ("Phone Number", "+91 9876543210") in report.filled


def test_without_a_country_the_phone_keeps_its_code():
    page = FakePage(greenhouse())
    fill_form(page, "greenhouse", replace(DETAILS, address={}))
    assert values(page)["Country"] == ""
    assert values(page)["Phone"] == "+91 9876543210"


def test_fields_that_have_a_value_are_kept():
    fields = lever()
    fields[0] = replace(fields[0], value="Asha R.")
    page = FakePage(fields)
    report = fill_form(page, "lever", DETAILS)
    assert page.value(1) == "Asha R."
    assert "Full name" not in [label for label, _ in report.filled]


def test_your_place_goes_in_the_location_box():
    for box in (
        Field(1, ("location-input", "location", "selectedLocation"), "Current location", "select"),
        Field(1, ("candidate-location",), "Location (City)", "select"),
        Field(1, ("a1b2",), "Location"),
    ):
        page = FakePage([box, Field(2, ("c3d4",), "Location preference", "select")])
        fill_form(page, "greenhouse", DETAILS)
        assert [item.value for item in page.fields()] == ["Pune, Maharashtra, India", ""]


def test_a_place_is_only_the_parts_you_gave():
    page = FakePage([Field(1, ("location",), "Current location", "select")])
    fill_form(page, "lever", replace(DETAILS, address={"city": "Pune", "country": "India"}))
    assert page.value(1) == "Pune, India"


def current_job():
    return [
        Field(1, ("org",), "Current company"),
        Field(2, ("c80d5e7d",), "Current Company"),
        Field(3, ("a1b2c3d4",), "Current Title"),
        Field(4, ("e5f6",), "Current company size", "select"),
    ]


def test_your_current_job_gives_the_company_and_title():
    page = FakePage(current_job())
    fill_form(page, "lever", DETAILS)
    assert [item.value for item in page.fields()] == ["Acme", "", "Backend Engineer", ""]
    page = FakePage(current_job()[1:])
    fill_form(page, "ashby", DETAILS)
    assert [item.value for item in page.fields()] == ["Acme", "Backend Engineer", ""]


SITE = {**DETAILS.links, "portfolio": "https://asha.dev"}


def test_links_go_in_their_boxes_on_lever():
    page = FakePage([
        Field(1, ("urls[LinkedIn]",), "LinkedIn URL"),
        Field(2, ("urls[Twitter]",), "Twitter URL"),
        Field(3, ("urls[GitHub]",), "GitHub URL"),
        Field(4, ("urls[Portfolio]",), "Portfolio URL"),
        Field(5, ("urls[Other]",), "Other website"),
    ])
    fill_form(page, "lever", replace(DETAILS, links=SITE))
    assert [item.value for item in page.fields()] == [
        "https://www.linkedin.com/in/asha", "", "https://github.com/asha", "https://asha.dev", "",
    ]


def test_links_are_found_by_their_label_on_greenhouse_and_ashby():
    for labels in (("LinkedIn Profile", "Website"), ("Linkedin Profile", "Portfolio or other website")):
        page = FakePage([Field(1, ("question_1",), labels[0]), Field(2, ("question_2",), labels[1])])
        fill_form(page, "greenhouse", replace(DETAILS, links=SITE))
        assert [item.value for item in page.fields()] == ["https://www.linkedin.com/in/asha", "https://asha.dev"]


def test_any_other_link_is_your_website():
    page = FakePage([Field(1, ("question_2",), "Website")])
    fill_form(page, "greenhouse", replace(DETAILS, links={**DETAILS.links, "blog": "https://asha.blog"}))
    assert page.value(1) == "https://asha.blog"


def test_the_resume_goes_first_as_lever_fills_empty_fields_from_it(tmp_path):
    resume = tmp_path / "resume.pdf"
    page = FakePage([*lever(), Field(4, ("resume-upload-input", "resume"), "Resume/CV", "file", required=True)])
    report = fill_form(page, "lever", DETAILS, resume=resume)
    assert page.filled[0] == ("Resume/CV", str(resume))
    assert ("Resume/CV", "resume.pdf") in report.filled


def test_only_a_box_for_files_gets_the_resume(tmp_path):
    page = FakePage([Field(1, ("b1",), "Resume link"), Field(2, ("c2",), "Resume", "file")])
    fill_form(page, "ashby", DETAILS, resume=tmp_path / "resume.docx")
    assert [item.value for item in page.fields()] == ["", str(tmp_path / "resume.docx")]


def test_a_resume_forms_cannot_read_is_left_for_you(tmp_path):
    page = FakePage([Field(1, ("resume",), "Resume/CV", "file")])
    fill_form(page, "greenhouse", DETAILS, resume=tmp_path / "resume.md")
    assert page.value(1) == ""


def test_without_a_current_job_the_company_is_left():
    page = FakePage(current_job())
    fill_form(page, "lever", replace(DETAILS, work=[Position("Developer", "Globex", "Mumbai", "2018-07", "2021-03")]))
    assert [item.value for item in page.fields()] == ["", "", "", ""]
