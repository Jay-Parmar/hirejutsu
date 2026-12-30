"""Answers with different meanings need separate confirmation."""

from dataclasses import replace

import pytest
from fakes import FakePage
from hirejutsu.answers import answer, employer_board
from hirejutsu.applicant import Applicant, ConfirmedAnswer, load_applicant
from hirejutsu.config import Config
from hirejutsu.fill import fill_form
from hirejutsu.forms import Field
from hirejutsu.workday import fill_step

URL = "https://jobs.lever.co/acme/role/apply"
RIGHT = "Are you authorized to work in India?"
PAY = "What is your expected annual salary (USD)?"
RIGHT_FACT = ConfirmedAnswer(URL, RIGHT, "Yes", "2025-01-01", "India")
PAY_FACT = ConfirmedAnswer(URL, PAY, "50000", "2025-01-01")
DETAILS = Applicant(answers={"authorized_to_work": "Yes", "needs_sponsorship": "No",
                             "notice_period": "30 days", "expected_salary": "50000"})


def test_global_answers_do_not_cross_countries_units_or_question_meanings():
    questions = [RIGHT, "Are you authorized to work in the United States?",
                 "Are you able to work without sponsorship?", "Do you require visa sponsorship?",
                 PAY, "What is your expected monthly salary (INR)?", "What is your earliest start date?"]
    fields = [Field(i, (f"a{i}",), label, required=True) for i, label in enumerate(questions)]
    page = FakePage(fields)
    page.goto(URL)
    assert fill_form(page, "lever", DETAILS).left == fields
    assert not page.filled
    scoped = replace(DETAILS, confirmed_answers=[RIGHT_FACT, PAY_FACT])
    report = fill_form(page, "lever", scoped)
    assert report.filled == [(RIGHT, "Yes"), (PAY, "50000")]
    assert report.answer_sources == [
        {"label": RIGHT, "confirmed_on": "2025-01-01"}, {"label": PAY, "confirmed_on": "2025-01-01"},
    ]


@pytest.mark.parametrize("change", [
    {"question": "What is your expected salary?"},
    {"question": "What is your expected annual salary in USD or SGD?"},
    {"question": "What is your expected monthly or annual salary in USD?"},
    {"answer": "4000 INR/month"},
    {"board": "https://jobs.lever.co/other"},
    {"board": "https://jobs.eu.lever.co/acme"},
    {"confirmed_on": "2099-01-01"},
    {"confirmed_on": "2025-02-30"},
])
def test_a_fact_must_match_the_employer_and_units(change):
    fact = replace(PAY_FACT, **change)
    assert answer(replace(DETAILS, confirmed_answers=[fact]), Field(0, label=fact.question), URL) == ""


@pytest.mark.parametrize("fact", [
    replace(RIGHT_FACT, country="United States"),
    replace(RIGHT_FACT, question="I consent to confirming that I am authorized to work in India"),
    replace(RIGHT_FACT, question="Are you able to work without sponsorship in India?"),
    replace(RIGHT_FACT, question="Are you authorized to work without sponsorship in India?"),
])
def test_an_ambiguous_or_negated_question_stays_manual(fact):
    assert answer(replace(DETAILS, confirmed_answers=[fact]), Field(0, label=fact.question), URL) == ""


def test_conflicting_facts_are_left_for_review():
    details = replace(DETAILS, confirmed_answers=[RIGHT_FACT, replace(RIGHT_FACT, answer="No")])
    assert answer(details, Field(0, label=RIGHT), URL) == ""


def test_workday_prior_employment_is_specific_to_the_board(tmp_path):
    (tmp_path / "applicant.yaml").write_text("""
confirmed_answers:
  - board: https://acme.wd5.myworkdayjobs.com/External
    question: Have you worked here before?
    answer: no
    confirmed_on: 2025-01-01
""", encoding="utf8")
    details = load_applicant(Config({}, tmp_path))
    page = FakePage([Field(1, ("previousWorker",), "Have you worked here before?", "radio", options=("Yes", "No"))])
    for board in ("other.wd5.myworkdayjobs.com/External", "acme.wd5.myworkdayjobs.com/Internal",
                  "wd5.myworkdaysite.com/recruiting/acme/University"):
        page.goto(f"https://{board}/job/123")
        fill_step(page, "My Information", details)
        assert page.value(1) == ""
    page.goto("https://wd5.myworkdaysite.com/recruiting/acme/en-US/External/job/123/apply")
    fill_step(page, "My Information", details)
    assert page.value(1) == "No"


@pytest.mark.parametrize("board", [
    "https://acme.wd5.myworkdayjobs.com",
    "https://acme.wd5.myworkdayjobs.com/en-US",
    "https://acme.wd5.myworkdayjobs.com/External%2Ffoo",
    "https://acme.wd5.myworkdayjobs.com/External/../Internal",
    "https://wd5.myworkdaysite.com/recruiting/acme",
    "https://wd5.myworkdaysite.com/en-US/recruiting/acme/en-US",
])
def test_workday_facts_without_a_valid_site_stay_manual(board):
    assert not employer_board(board)
    details = replace(DETAILS, confirmed_answers=[replace(PAY_FACT, board=board)])
    assert not answer(details, Field(0, label=PAY), "https://acme.wd5.myworkdayjobs.com/External/job/123")


def test_board_names_keep_their_region_and_tenant():
    assert employer_board("https://boards.eu.greenhouse.io/Acme/jobs/1") == "job-boards.eu.greenhouse.io/Acme"
    assert employer_board("https://wd5.myworkdaysite.com/recruiting/acme/a") == "acme.wd5.myworkdayjobs.com/a"
    assert not employer_board("https://job-boards.greenhouse.io/embed/job_app?for=acme")
    assert not employer_board("https://jobs.lever.co.invalid/acme")


def test_choices_must_match_even_when_a_dropdown_uses_similar_amounts():
    details = replace(DETAILS, confirmed_answers=[PAY_FACT])
    item = Field(0, label=PAY, kind="select", options=("50.000", "50000"))
    assert answer(details, item, URL) == ""
    assert answer(details, replace(item, options=()), URL) == ""
    assert answer(details, replace(item, options=("50000",)), URL) == "50000"
    assert answer(details, replace(item, kind="text", max_length=3), URL) == ""


def test_leave_different_notice_units_and_relocation_assistance_to_the_applicant():
    details = replace(DETAILS, answers={**DETAILS.answers, "willing_to_relocate": "Yes"})
    for label in ("What is your notice period in weeks?", "Is your notice period under a month?",
                  "Do you need relocation assistance?"):
        assert answer(details, Field(0, label=label, kind="select"), URL) == ""
