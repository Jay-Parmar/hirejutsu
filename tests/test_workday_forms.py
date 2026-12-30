import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fakes import FakePage
from hirejutsu.answers import employer_board
from hirejutsu.applicant import Applicant, Position, School
from hirejutsu.browser import WorkdayPage
from hirejutsu.config import Config
from hirejutsu.errors import ConfigError, HirejutsuError
from hirejutsu.forms import WindowClosed, best_option
from hirejutsu.workday import (
    Field,
    Want,
    fill_step,
    find,
    hosted_job_link,
    job_identity,
    load_settings,
    save_fields,
    step_name,
    steps,
)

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

FIELDS = [
    Field(1, ("legalName--firstName",), "Given Name(s)"),
    Field(2, (), "Local Given Name(s)"),
    Field(3, (), "First Name"),
    Field(4, ("jobTitle",), "Job Title", section="Work Experience", entry=1),
    Field(5, ("jobTitle",), "Job Title", section="Work Experience", entry=2),
]
FIRST_NAME = ("legalName--firstName", "legalNameSection_firstName")
POSTING = "https://acme.wd5.myworkdayjobs.com/External/job/Pune/Developer_JR123-1"
RECRUITING = "https://wd5.myworkdaysite.com/en-US/recruiting/acme/External/job/Delhi/Engineer_JR123-1"


@pytest.mark.parametrize("link", [
    POSTING, POSTING + "/apply", POSTING + "/apply/applyManually", RECRUITING,
    RECRUITING + "/apply/autofillWithResume", "https://acme.myworkdayjobs.com/en-US/External/job/123",
])
def test_hosted_job_links_keep_the_posting_and_drop_tracking(link):
    assert hosted_job_link(link + "/?source=private#application") == link
    assert hosted_job_link(link.removeprefix("https://")) == link


@pytest.mark.parametrize("link", [
    "http://acme.wd5.myworkdayjobs.com/External/job/123",
    "https://acme.wd5.myworkdayjobs.com/External",
    "https://acme.wd5.myworkdayjobs.com/External/job/apply",
    "https://acme.wd5.myworkdayjobs.com/External/job/123/apply/redirect",
    "https://acme.wd5.myworkdayjobs.com/External/job/%2e%2e",
    "https://acme.wd5.myworkdayjobs.com/External/job/123%2F%2e%2e",
    "https://acme.wd5.myworkdayjobs.com/External/job/123\\other",
    "https://acme.wd5.myworkdayjobs.com:443/External/job/123",
    "https://acme.wd5.myworkdayjobs.com.example/External/job/123",
    "https://user@acme.wd5.myworkdayjobs.com/External/job/123",
    "https://wd5.myworkdaysite.com/en-US/External/job/123",
    "https://[bad/External/job/123",
    "https://example.org/External/job/123",
    "https://acme.wd5.myworkdayjobs.com/External/job/bad\ninput",
])
def test_only_supported_workday_postings_can_identify_a_job(link):
    assert hosted_job_link(link) == job_identity(link) == ""


def test_workday_identity_keeps_tenant_site_and_full_requisition():
    assert job_identity(POSTING) == job_identity(RECRUITING + "/apply/applyManually?source=private")
    assert job_identity(POSTING) == job_identity(RECRUITING.replace("en-US/recruiting/acme", "recruiting/acme/en-US"))
    for before, after in (("acme", "other"), ("wd5", "wd1"), ("External", "University"), ("JR123-1", "JR123")):
        assert job_identity(POSTING) != job_identity(RECRUITING.replace(before, after))
    assert employer_board(RECRUITING) == employer_board(POSTING) == "acme.wd5.myworkdayjobs.com/external"
    assert employer_board(RECRUITING) != employer_board(RECRUITING.replace("acme", "other"))


def test_find_looks_for_the_automation_id_first():
    assert find(FIELDS, Want("Asha", FIRST_NAME, r"first name")).ref == 1


def test_find_falls_back_to_the_start_of_the_label():
    assert find(FIELDS, Want("Asha", ("firstName",), r"first name")).ref == 3
    assert find(FIELDS[1:], Want("Asha", ("firstName",), r"given name")) is None


def test_find_keeps_to_the_section_and_entry():
    assert find(FIELDS, Want("Dev", ("jobTitle",), section=r"experience", entry=2)).ref == 5
    assert find(FIELDS, Want("Dev", ("jobTitle",), section=r"education", entry=2)) is None
    assert find(FIELDS, Want("Dev", ("jobTitle",))) is None


def test_step_name_comes_from_the_progress_bar():
    assert step_name("current step 2 of 6 My Information") == "My Information"
    assert step_name("current step 4 of 7 Application Questions") == "Application Questions"
    assert step_name("current step 6 of 7 Voluntary Self-Identification") == "Self Identify"
    assert step_name("current step 7 of 7 Review") == "Review"


def test_step_name_knows_the_step_containers_of_older_pages():
    assert step_name("contactInformationPage") == "My Information"
    assert step_name("applyFlowMyExpPage") == "My Experience"
    assert step_name("voluntaryDisclosuresPage") == "Voluntary Disclosures"
    assert step_name("selfIdentificationPage") == "Self Identify"


def test_other_steps_keep_their_label():
    assert step_name("current step 1 of 6 Custom step") == "Custom step"


def test_autofill_is_a_resume_step_and_review_always_stops_filling():
    assert step_name("current step 1 of 6 Autofill with Resume") == "Autofill with Resume"
    assert step_name("applyFlowAutofillWithResumePage") == "Autofill with Resume"
    assert step_name("Review My Experience") == "Review"


def test_best_option_prefers_the_exact_option():
    assert best_option("No", ["No, never", "No"]) == 1


def test_best_option_takes_an_option_that_starts_with_the_answer():
    assert best_option("India", ["Indonesia (+62)", "India (+91)"]) == 1
    assert best_option("No", ["Yes, I have a disability", "No, I do not have a disability"]) == 1


def test_best_option_ignores_case_and_punctuation():
    assert best_option("b.e.", ["B.Tech", "BE"]) == 1
    assert best_option("mobile", ["Home", "Mobile/Cell"]) == 1


def test_best_option_needs_whole_words():
    assert best_option("No", ["None of the above"]) is None
    assert best_option("Male", ["Female"]) is None


def test_best_option_needs_an_answer():
    assert best_option("", ["Yes", "No"]) is None


def my_information():
    """The My Information step as Workday shows it, with India already picked as the country."""
    return [
        Field(1, ("source",), "How Did You Hear About Us?", "select", required=True),
        Field(2, ("candidateIsPreviousWorker",), "Have you previously worked for Acme?", "radio", options=("Yes", "No")),
        Field(3, ("country",), "Country", "select", "India", required=True),
        Field(4, ("legalName--firstName",), "Given Name(s)", required=True),
        Field(5, ("legalName--lastName",), "Family Name"),
        Field(6, ("addressLine1",), "Address Line 1", required=True),
        Field(7, ("city",), "City", required=True),
        Field(8, ("countryRegion",), "State", "select", options=("Gujarat", "Maharashtra")),
        Field(9, ("postalCode",), "Postal Code"),
        Field(10, ("phoneType",), "Phone Device Type", "select", options=("Landline", "Mobile")),
        Field(11, ("countryPhoneCode",), "Country Phone Code", "prompt", options=("Indonesia (+62)", "India (+91)")),
        Field(12, ("phoneNumber",), "Phone Number", required=True),
        Field(13, ("extension",), "Phone Extension"),
    ]


def test_my_information_is_filled_from_the_details():
    page = FakePage(my_information())
    report = fill_step(page, "My Information", DETAILS)
    values = {item.ref: item.value for item in page.fields()}
    assert values == {
        1: "LinkedIn", 2: "", 3: "India", 4: "Asha", 5: "Rao", 6: "12 MG Road", 7: "Pune", 8: "Maharashtra",
        9: "411001", 10: "Mobile", 11: "India (+91)", 12: "9876543210", 13: "",
    }
    assert ("Given Name(s)", "Asha") in report.filled
    assert [item.label for item in report.left] == ["Have you previously worked for Acme?", "Phone Extension"]


def test_fields_that_have_a_value_are_kept():
    fields = my_information()
    fields[3] = replace(fields[3], value="ASHA")
    page = FakePage(fields)
    fill_step(page, "My Information", DETAILS)
    assert page.value(4) == "ASHA"
    assert "Given Name(s)" not in [label for label, _ in page.filled]


@pytest.mark.parametrize("field", [
    Field(20, ("email",), "Email", value="other@example.org"),
    Field(20, (), "Email Address", value="other@example.org"),
    Field(20, ("legalName--firstName",), "Given Name(s)", value="Priya"),
    Field(20, ("legalNameSection_lastName",), "Family Name", value="Singh"),
    Field(20, ("phone-number",), "Phone", value="9876543211"),
])
def test_a_conflicting_account_stops_before_any_field_is_filled(field):
    page = FakePage([*my_information(), field])
    with pytest.raises(HirejutsuError, match="Workday account") as error:
        fill_step(page, "My Information", DETAILS)
    assert page.filled == [] and field.value not in str(error.value)


def test_matching_contact_details_allow_formatting_differences():
    page = FakePage([
        Field(1, ("email",), "Email", value=" ASHA@example.com "),
        Field(2, ("phoneNumber",), "Phone Number", value="+91 98765-43210"),
        Field(3, FIRST_NAME, "Given Name(s)"),
    ])
    fill_step(page, "My Information", DETAILS)
    assert page.filled == [("Given Name(s)", "Asha")]


@pytest.mark.parametrize("step", ["Autofill with Resume", "My Experience"])
def test_account_mismatch_blocks_uploads_and_adding_entries(tmp_path, step):
    fields = [resume_box(), Field(2, ("email",), "Email", value="other@example.org")]
    page = FakePage(fields, entries={"Work Experience": work_entry()})
    with pytest.raises(HirejutsuError, match="Workday account"):
        fill_step(page, step, DETAILS, resume=tmp_path / "resume.pdf")
    assert page.filled == [] and page.fields() == fields


def test_account_is_checked_again_just_before_an_upload(tmp_path):
    class ChangedAccount(FakePage):
        def fields(self):
            fields = super().fields()
            self.items[2] = replace(self.items[2], value="other@example.org")
            return fields

    page = ChangedAccount([resume_box(), Field(2, ("email",), "Email", value=DETAILS.email)])
    with pytest.raises(HirejutsuError, match="Workday account"):
        fill_step(page, "Autofill with Resume", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.filled == []


def test_a_different_account_after_refresh_stops_the_next_write():
    class ChangedAccount(FakePage):
        def fill(self, field, value):
            result = super().fill(field, value)
            self.items[3] = Field(3, ("email",), "Email", value="other@example.org")
            return result

    page = ChangedAccount([Field(1, FIRST_NAME, "First Name"), Field(2, (), "Last Name")])
    with pytest.raises(HirejutsuError, match="Workday account"):
        fill_step(page, "My Information", DETAILS)
    assert page.filled == [("First Name", "Asha")]


@pytest.mark.parametrize("ids", [("addressLine2",), ("addressSection_addressLine2",), ()])
def test_second_address_line_requires_an_explicit_value_and_preserves_existing_text(ids):
    page = FakePage([Field(1, ids, "Address Line 2", required=True)])
    fill_step(page, "My Information", DETAILS)
    assert page.value(1) == ""
    fill_step(page, "My Information", replace(DETAILS, address={"line2": "Unit 5"}))
    fill_step(page, "My Information", replace(DETAILS, address={"line2": "Unit 9"}))
    assert page.value(1) == "Unit 5"


def test_older_pages_are_filled_by_their_ids():
    page = FakePage([
        Field(1, ("legalNameSection_firstName",), "First Name"),
        Field(2, ("addressSection_city",), "City or Town"),
        Field(3, ("phone-device-type",), "Phone Device Type", "select"),
        Field(4, ("phone-number",), "Phone"),
        Field(5, ("previousWorker",), "Have you worked here before?", "radio", options=("Yes", "No")),
    ])
    fill_step(page, "My Information", DETAILS)
    assert [item.value for item in page.fields()] == ["Asha", "Pune", "Mobile", "9876543210", ""]


def test_fields_without_known_ids_are_found_by_label():
    page = FakePage([Field(1, ("a1b2",), "First Name"), Field(2, ("c3d4",), "Last Name"), Field(3, (), "Email Address")])
    fill_step(page, "My Information", DETAILS)
    assert [item.value for item in page.fields()] == ["Asha", "Rao", "asha@example.com"]


def test_prior_employment_is_never_a_global_answer():
    page = FakePage(my_information())
    fill_step(page, "My Information", replace(DETAILS, answers={"worked_here_before": "Yes"}))
    assert page.value(2) == ""
    assert page.value(1) == ""


def work_entry():
    """The fields of one Work Experience entry."""
    return [
        Field(0, ("jobTitle",), "Job Title", required=True),
        Field(0, ("companyName",), "Company", required=True),
        Field(0, ("location",), "Location"),
        Field(0, ("currentlyWorkHere",), "I currently work here", "checkbox"),
        Field(0, ("startDate", "dateSectionMonth-input", "dateSectionYear-input"), "From", "date", required=True),
        Field(0, ("endDate", "dateSectionMonth-input", "dateSectionYear-input"), "To", "date"),
        Field(0, ("roleDescription",), "Role Description", "textarea"),
    ]


def test_each_job_gets_a_work_experience_entry():
    page = FakePage(entries={"Work Experience": work_entry()})
    fill_step(page, "My Experience", DETAILS)
    assert page.entry_values("Work Experience") == {
        1: {
            "Job Title": "Backend Engineer", "Company": "Acme", "Location": "Pune", "I currently work here": "Yes",
            "From": "04/2021", "To": "", "Role Description": "Built the payments API.",
        },
        2: {
            "Job Title": "Developer", "Company": "Globex", "Location": "Mumbai", "I currently work here": "",
            "From": "07/2018", "To": "03/2021", "Role Description": "",
        },
    }


def test_an_entry_workday_filled_from_the_resume_is_completed():
    filled = [replace(item, ref=number, section="Work Experience", entry=1) for number, item in enumerate(work_entry(), 1)]
    filled[0] = replace(filled[0], value="Developer")
    filled[1] = replace(filled[1], value="Globex Corp")
    page = FakePage(filled, entries={"Work Experience": work_entry()})
    fill_step(page, "My Experience", DETAILS)
    jobs = page.entry_values("Work Experience")
    assert (jobs[1]["Company"], jobs[1]["From"], jobs[1]["To"]) == ("Globex Corp", "07/2018", "03/2021")
    assert (jobs[2]["Company"], jobs[2]["From"]) == ("Acme", "04/2021")
    assert len(jobs) == 2


def parsed_position(number=1, title="Backend Engineer", start="04/2021", end="", current="", company="Acme"):
    values = {"jobTitle": title, "startDate": start, "endDate": end, "companyName": company, "currentlyWorkHere": current}
    return [replace(item, ref=number * 10 + i, section="Work Experience", entry=number,
                    value=values.get(item.ids[0], "")) for i, item in enumerate(work_entry())]


@pytest.mark.parametrize("change", [
    {"title": "Senior Backend Engineer"}, {"title": ""}, {"start": "04/2019"}, {"end": "01/2023"},
])
def test_different_or_unclear_positions_at_an_employer_stay_manual(change):
    fields = parsed_position(**change)
    page = FakePage(fields, entries={"Work Experience": work_entry()})
    fill_step(page, "My Experience", Applicant(work=DETAILS.work[:1]))
    assert page.fields() == fields
    assert page.filled == []


def test_a_previous_position_cannot_overwrite_a_current_one():
    page = FakePage(parsed_position(title="Developer", company="Globex", start="07/2018", current="Yes"))
    fill_step(page, "My Experience", Applicant(work=DETAILS.work[1:]))
    assert page.filled == []


def test_positions_with_the_same_title_at_one_employer_follow_the_dates():
    older = replace(DETAILS.work[0], start="2018-07", end="2021-03", description="Wrote the first reports.")
    page = FakePage([*parsed_position(start="07/2018", end="03/2021"), *parsed_position(2, start="4/2021")])
    fill_step(page, "My Experience", Applicant(work=[DETAILS.work[0], older]))
    rows = page.entry_values("Work Experience")
    assert rows[1]["Role Description"] == older.description
    assert rows[2]["Role Description"] == DETAILS.work[0].description
    assert rows[1]["I currently work here"] == ""


@pytest.mark.parametrize("old_first", [True, False])
def test_a_distinct_position_can_be_added_when_the_other_one_is_identified(old_first):
    current = DETAILS.work[0]
    older = replace(current, start="2018-07", end="2021-03", description="Earlier role.")
    work = [older, current] if old_first else [current, older]
    page = FakePage(parsed_position(start="07/2018", end="03/2021"), entries={"Work Experience": work_entry()})
    fill_step(page, "My Experience", Applicant(work=work))
    rows = page.entry_values("Work Experience")
    assert rows[1]["Role Description"] == older.description
    assert rows[2]["Role Description"] == current.description


def test_conflicting_positions_without_dates_do_not_get_the_first_description():
    older = replace(DETAILS.work[0], start="2018-07", end="2021-03")
    page = FakePage(parsed_position(start=""), entries={"Work Experience": work_entry()})
    fill_step(page, "My Experience", Applicant(work=[DETAILS.work[0], older]))
    assert page.filled == [] and len(page.entry_values("Work Experience")) == 1


def test_two_identical_existing_positions_stay_manual():
    page = FakePage([*parsed_position(), *parsed_position(2)])
    fill_step(page, "My Experience", Applicant(work=DETAILS.work[:1]))
    assert page.filled == []


def test_the_company_name_is_not_a_bag_of_words():
    page = FakePage(parsed_position(company="Acme Real Estate"))
    fill_step(page, "My Experience", Applicant(work=DETAILS.work[:1]))
    assert page.filled == []


def test_jobs_need_a_section_to_go_in():
    page = FakePage([Field(1, ("other",), "Other")])
    report = fill_step(page, "My Experience", DETAILS)
    assert report.filled == []


def school_entry():
    """The fields of one Education entry."""
    return [
        Field(0, ("schoolName",), "School or University", required=True),
        Field(0, ("degree",), "Degree", "select", options=("Bachelor of Arts", "BE", "Master's Degree")),
        Field(0, ("fieldOfStudy",), "Field of Study", "prompt"),
        Field(0, ("gradeAverage",), "Overall Result (GPA)"),
        Field(0, ("firstYearAttended", "dateSectionYear-input"), "From", "date"),
        Field(0, ("lastYearAttended", "dateSectionYear-input"), "To", "date"),
    ]


def test_each_school_gets_an_education_entry():
    page = FakePage(entries={"Work Experience": work_entry(), "Education": school_entry()})
    fill_step(page, "My Experience", DETAILS)
    assert page.entry_values("Education") == {
        1: {
            "School or University": "Pune University", "Degree": "BE", "Field of Study": "Computer Engineering",
            "Overall Result (GPA)": "8.1", "From": "2014", "To": "2018",
        },
    }


def test_skills_from_the_resume_go_in_the_skills_box():
    page = FakePage([Field(1, ("skills",), "Type to Add Skills", "prompt", options=("Python", "Django", "AWS"))])
    report = fill_step(page, "My Experience", DETAILS, skills=["Python", "Kubernetes", "AWS"])
    assert page.value(1) == "Python, AWS"
    assert ("Type to Add Skills", "Python, AWS") in report.filled


def test_skills_already_in_the_box_are_kept():
    page = FakePage([Field(1, ("skills",), "Skills", "prompt", "Java")])
    fill_step(page, "My Experience", DETAILS, skills=["Python"])
    assert page.value(1) == "Java"


def test_a_skills_box_removed_after_a_pick_keeps_the_successful_pick():
    class LimitedSkills(FakePage):
        def fill(self, field, value):
            result = super().fill(field, value)
            del self.items[field.ref]
            return result

    page = LimitedSkills([Field(1, ("skills",), "Skills", "prompt")])
    report = fill_step(page, "My Experience", DETAILS, skills=["Python", "Django"])
    assert page.filled == report.filled == [("Skills", "Python")]


def resume_box(value="", section="Resume/CV"):
    return Field(1, ("file-upload-input-ref",), "Upload a file (5MB max)", "file", value, section=section)


def test_a_pdf_or_docx_resume_is_uploaded(tmp_path):
    for name in ("resume.pdf", "Resume.DOCX"):
        page = FakePage([resume_box()])
        report = fill_step(page, "My Experience", DETAILS, resume=tmp_path / name)
        assert page.value(1) == str(tmp_path / name)
        assert ("Upload a file (5MB max)", name) in report.filled


def test_other_resumes_are_not_uploaded(tmp_path):
    page = FakePage([resume_box()])
    fill_step(page, "My Experience", DETAILS, resume=tmp_path / "resume.txt")
    assert page.value(1) == ""


def test_an_uploaded_file_is_kept(tmp_path):
    page = FakePage([resume_box("old.pdf")])
    fill_step(page, "My Experience", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.value(1) == "old.pdf"


def test_only_the_resume_box_gets_the_resume(tmp_path):
    page = FakePage([resume_box(section="Cover Letter")])
    fill_step(page, "My Experience", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.value(1) == ""


def test_user_selected_autofill_uploads_only_the_resume(tmp_path):
    page = FakePage([resume_box(section=""), Field(2, ("legalName--firstName",), "First Name")])
    report = fill_step(page, "Autofill with Resume", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.value(1) == str(tmp_path / "resume.pdf") and page.value(2) == ""
    assert report.filled == [("Upload a file (5MB max)", "resume.pdf")]


def test_file_types_label_is_an_upload_only_on_the_dedicated_autofill_step(tmp_path):
    label = "Upload either DOC, DOCX, HTML, PDF, or TXT file types (5MB max)"
    page = FakePage([replace(resume_box(section=""), label=label)])
    fill_step(page, "My Experience", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.filled == []
    fill_step(page, "Autofill with Resume", DETAILS, resume=tmp_path / "resume.pdf")
    assert page.filled == [(label, str(tmp_path / "resume.pdf"))]


@pytest.mark.parametrize("fields", [
    [resume_box("uploaded")],
    [resume_box(section="Cover Letter")],
    [replace(resume_box(), kind="text")],
    [resume_box(), replace(resume_box(), ref=2)],
])
def test_autofill_leaves_existing_ambiguous_or_wrong_uploads_untouched(tmp_path, fields):
    page = FakePage(fields)
    for step in ("Autofill with Resume", "My Experience"):
        fill_step(page, step, DETAILS, resume=tmp_path / "resume.pdf")
    assert page.filled == []


def website_entry():
    return [Field(0, ("url",), "URL", required=True)]


def test_links_go_in_the_linkedin_box_and_websites():
    page = FakePage([Field(1, ("linkedInAccount",), "LinkedIn", section="Social Network URLs")], {"Websites": website_entry()})
    fill_step(page, "My Experience", DETAILS)
    assert page.value(1) == "https://www.linkedin.com/in/asha"
    assert page.entry_values("Websites") == {1: {"URL": "https://github.com/asha"}}


def test_without_a_linkedin_box_every_link_is_a_website():
    page = FakePage(entries={"Websites": website_entry()})
    fill_step(page, "My Experience", DETAILS)
    assert page.entry_values("Websites") == {
        1: {"URL": "https://www.linkedin.com/in/asha"},
        2: {"URL": "https://github.com/asha"},
    }


def test_websites_already_listed_are_not_added_again():
    listed = Field(1, ("url",), "URL", value="github.com/asha", section="Websites", entry=1)
    page = FakePage([listed], {"Websites": website_entry()})
    fill_step(page, "My Experience", DETAILS)
    assert page.entry_values("Websites") == {1: {"URL": "github.com/asha"}, 2: {"URL": "https://www.linkedin.com/in/asha"}}


ANSWERS = {
    "notice_period": "30 days", "needs_sponsorship": "No", "authorized_to_work": "Yes",
    "expected_salary": "18 LPA", "current_salary": "12 LPA", "willing_to_relocate": "Yes",
}


def test_questions_get_the_answer_their_text_asks_for():
    page = FakePage([
        Field(1, ("a1",), "What is your notice period?"),
        Field(2, ("b2",), "Will you now or in the future require visa sponsorship?", "select", options=("Yes", "No")),
        Field(3, ("c3",), "Are you legally authorized to work in India?", "radio", options=("Yes", "No")),
        Field(4, ("d4",), "What are your salary expectations?", "textarea"),
        Field(5, ("e5",), "What is your current CTC?"),
        Field(6, ("f6",), "Are you willing to relocate to Bengaluru?", "select", options=("Yes", "No")),
        Field(7, ("g7",), "Why do you want to work here?", "textarea"),
    ])
    report = fill_step(page, "Application Questions", replace(DETAILS, answers=ANSWERS))
    assert [item.value for item in page.fields()] == ["30 days", "", "", "", "", "Yes", ""]
    assert [item.ref for item in report.left] == [2, 3, 4, 5, 7]


def test_a_question_that_fits_two_answers_is_left():
    question = "Are you authorized to work in the US without needing sponsorship?"
    page = FakePage([Field(1, ("a1",), question, "select", options=("Yes", "No"))])
    fill_step(page, "Application Questions", replace(DETAILS, answers=ANSWERS))
    assert page.value(1) == ""


def test_questions_without_an_answer_are_left():
    page = FakePage([Field(1, ("a1",), "What is your notice period?")])
    fill_step(page, "Application Questions", replace(DETAILS, answers={}))
    assert page.value(1) == ""


def test_disclosures_are_answered_only_when_you_gave_an_answer():
    page = FakePage([
        Field(1, ("gender",), "Gender", "select", options=("Male", "Female", "I do not wish to answer")),
        Field(2, ("a1",), "Please select your ethnicity", "select", options=("Asian", "White")),
        Field(3, ("veteranStatus",), "Veteran Status", "select", options=("I am not a veteran", "I am a veteran")),
    ])
    fill_step(page, "Voluntary Disclosures", replace(DETAILS, answers={"gender": "Female", "ethnicity": "Asian"}))
    assert [item.value for item in page.fields()] == ["Female", "Asian", ""]


def test_the_disability_form_is_answered_by_its_choices():
    choices = ("Yes, I have a disability", "No, I do not have a disability", "I do not want to answer")
    page = FakePage([
        Field(1, ("name",), "Name"),
        Field(2, ("a1",), "Please check one of the boxes below:", "checkboxes", options=choices),
    ])
    fill_step(page, "Self Identify", replace(DETAILS, answers={"disability": "No"}))
    assert page.value(2) == "No, I do not have a disability"
    assert page.value(1) == ""


def test_nothing_that_asks_you_to_agree_is_answered():
    page = FakePage([
        Field(1, ("a1",), "I agree to relocate if the role needs it", "select", options=("Yes", "No")),
        Field(2, ("b2",), "I consent to sharing my gender", "select", options=("Female", "Male")),
        Field(3, ("c3",), "I acknowledge the terms of the privacy notice", "checkboxes", options=("Yes, I have a disability",)),
    ])
    answers = {"willing_to_relocate": "Yes", "gender": "Female", "disability": "Yes"}
    for step in ("Application Questions", "Voluntary Disclosures", "Self Identify"):
        fill_step(page, step, replace(DETAILS, answers=answers))
    assert [item.value for item in page.fields()] == ["", "", ""]


def test_each_step_shows_once_per_visit_until_review():
    page = FakePage([Field(1, ("a1",), "A")], steps=[
        "", "current step 1 of 4 Autofill with Resume", "current step 2 of 4 My Information",
        "current step 2 of 4 My Information", "", "current step 3 of 4 My Experience",
        "current step 4 of 4 Review", "current step 3 of 4 My Experience",
    ])
    assert list(steps(page)) == ["Autofill with Resume", "My Information", "My Experience"]


def test_hosted_steps_allow_manual_sign_in_then_the_same_workday_posting():
    page = FakePage(my_information(), steps=["", "My Information", "Review"])
    page.goto(RECRUITING + "/apply/applyManually")
    assert list(steps(page, expected_link=POSTING)) == ["My Information"]


@pytest.mark.parametrize("label", [
    "current step 1 of 7 Create Account/Sign In", "Sign In", "Create an Account",
    "Verify Your Email", "applyFlowLoginPage",
])
def test_sign_in_does_not_read_any_fields_and_resumes_on_the_selected_job(label):
    class WithLogin(FakePage):
        def step(self):
            text = super().step()
            self.goto("https://identity.example.org/" if text == label else POSTING)
            return text

        def fields(self):
            assert self.url == POSTING
            return super().fields()

    page = WithLogin(my_information(), steps=[label, "My Information", label, "My Information", "Review"])
    assert list(steps(page, expected_link=POSTING)) == ["My Information", "My Information"]


@pytest.mark.parametrize("unexpected", [
    POSTING.replace("acme", "other"), POSTING.replace("JR123", "JR124"), POSTING.replace("https:", "http:"),
    "https://example.org/External/job/Pune/Developer_JR123-1",
])
def test_steps_stop_when_the_next_form_belongs_to_another_job_or_site(unexpected):
    page = FakePage(my_information(), steps=["My Information", "My Experience", "Review"])
    page.goto(POSTING)
    showing = steps(page, expected_link=POSTING)
    assert next(showing) == "My Information"
    page.goto(unexpected)
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        next(showing)


def test_steps_recheck_destination_when_a_form_redirects_during_loading():
    class RedirectingPage(FakePage):
        def fields(self):
            self.goto(POSTING.replace("JR123", "JR124"))
            return super().fields()

    page = RedirectingPage(my_information(), steps=["My Information", "Review"])
    page.goto(POSTING)
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        next(steps(page, expected_link=POSTING))


def test_another_tab_can_handle_manual_sign_in_but_cannot_receive_the_next_field():
    posting = Mock(url=POSTING)
    other = Mock(url="https://login.example.org/")
    posting.is_closed.return_value = other.is_closed.return_value = False
    context = SimpleNamespace(pages=[posting])
    page = WorkdayPage(context, RuntimeError)
    page.goto(POSTING)
    context.pages.append(other)
    other.evaluate.return_value = ""
    assert page.step() == ""
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        page.fill(resume_box(), "resume.pdf")
    other.locator.assert_not_called()
    other.url = RECRUITING + "/apply/applyManually"
    assert page.fill(resume_box(), "resume.pdf")
    other.locator.return_value.locator.return_value.first.set_input_files.assert_called_once_with("resume.pdf")
    other.url = RECRUITING.replace("JR123", "JR124")
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        page.fill(Field(1, FIRST_NAME, "First name"), "Asha")


def test_a_dropdown_must_still_belong_to_the_selected_posting_when_its_options_arrive():
    tab = Mock(url=POSTING)
    tab.is_closed.return_value = False
    page = WorkdayPage(SimpleNamespace(pages=[tab]), RuntimeError)
    page.goto(POSTING)

    def options(*args):
        tab.url = POSTING.replace("acme", "other")
        return ["India"]

    tab.evaluate.side_effect = options
    with pytest.raises(HirejutsuError, match="selected Workday job"):
        page.fill(Field(1, ("country",), "Country", "select"), "India")
    assert tab.locator.call_count == 1


def test_closing_the_window_ends_the_steps():
    shown = steps(FakePage([Field(1, ("a1",), "A")], steps=["current step 2 of 4 My Information", ""]))
    assert next(shown) == "My Information"
    with pytest.raises(WindowClosed):
        next(shown)


def test_a_step_shows_once_its_fields_stop_changing():
    class LoadingPage(FakePage):
        looks = 0

        def fields(self):
            self.looks += 1
            return [Field(number, (str(number),), str(number)) for number in range(min(self.looks, 3))]

    page = LoadingPage(steps=["current step 2 of 4 My Information", ""])
    assert next(steps(page)) == "My Information"
    assert page.looks == 4


def test_saved_fields_never_hold_their_values(tmp_path):
    page = FakePage([Field(1, ("legalName--firstName",), "Given Name(s)", value="Asha", required=True, section="Legal Name")])
    link = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Engineer_R1/apply?source=LinkedIn"
    path = save_fields(page, "My Information", link, tmp_path / "logs")
    assert path.parent == tmp_path / "logs"
    assert path.name.startswith("workday-") and path.name.endswith("-my-information.json")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "step": "My Information",
        "url": "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/Engineer_R1/apply",
        "fields": [{"ids": ["legalName--firstName"], "label": "Given Name(s)", "type": "text", "required": True,
                    "section": "Legal Name", "entry": 0}],
    }
    assert "Asha" not in path.read_text(encoding="utf-8")


def test_settings_default_to_edge_with_a_profile_in_the_data_folder(tmp_path):
    settings = load_settings(Config({}, tmp_path))
    assert settings == {"browser": "msedge", "profile_folder": tmp_path.resolve() / "browser", "max_skills": 10}


def test_unknown_browsers_are_refused(tmp_path):
    with pytest.raises(ConfigError, match="msedge, chrome or chromium"):
        load_settings(Config({"workday": {"browser": "firefox"}}, tmp_path))


def test_the_browser_profile_stays_in_the_data_folder(tmp_path):
    edge = tmp_path / "AppData" / "Local" / "Microsoft" / "Edge" / "User Data"
    for folder in (str(edge), "."):
        with pytest.raises(ConfigError, match="inside the data folder"):
            load_settings(Config({"workday": {"profile_folder": folder}}, tmp_path / "home"))


def test_a_step_that_keeps_changing_shows_after_ten_seconds():
    class BusyPage(FakePage):
        looks = 0

        def fields(self):
            self.looks += 1
            return [Field(self.looks, (str(self.looks),), "Loading")]

    page = BusyPage(steps=["current step 2 of 4 My Information", ""])
    assert next(steps(page)) == "My Information"
    assert page.waited == 10


def test_only_required_check_boxes_are_left_for_you():
    page = FakePage([
        Field(1, ("preferredCheck",), "I have a preferred name", "checkbox"),
        Field(2, ("acceptTermsAndAgreements",), "I consent to the terms", "checkbox", required=True),
    ])
    report = fill_step(page, "My Information", DETAILS)
    assert [item.label for item in report.left] == ["I consent to the terms"]


def test_each_question_gets_its_own_answer():
    page = FakePage([
        Field(1, ("a1", "multiSelectContainer"), "Why do you want this job?", "prompt"),
        Field(2, ("b2", "multiSelectContainer"), "What is your notice period?", "prompt"),
    ])
    fill_step(page, "Application Questions", replace(DETAILS, answers=ANSWERS))
    assert [item.value for item in page.fields()] == ["", "30 days"]
