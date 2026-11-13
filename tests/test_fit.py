import logging
from pathlib import Path

import pytest

from hirejutsu.config import Config
from hirejutsu.errors import HirejutsuError
from hirejutsu.fit import SHOWN, Fit, fits, job_skills, reason, resume_fit, resume_texts
from hirejutsu.models import Job, Profile

RESUME = "Asha Rao\nSkills: Python, Django\n- Built APIs in python with Postgres on AWS\n"


def job(description, title="Software Engineer"):
    return Job("demo", "1", title, "Acme", "https://x/1", description=description)


def test_a_job_names_skills_from_the_list_and_your_own():
    found = job_skills(job("We build on Django and Frobnicate.\nPostgres too.", "Python Developer"),
                       ["python", "frobnicate", "Rust"])
    assert found == [("Python", "other"), ("Django", "other"), ("frobnicate", "other"), ("PostgreSQL", "other")]


def test_empty_skills_in_the_config_are_left_out():
    assert job_skills(job("We use Python."), ["", "  "]) == [("Python", "other")]


def test_skills_under_a_required_heading_come_first():
    description = "You will build services in Go and Kafka\nRequirements:\n- Python and SQL\nAbout us:\n- We run on AWS"
    assert job_skills(job(description), []) == [
        ("Python", "required"), ("SQL", "required"), ("Go", "other"), ("Apache Kafka", "other"), ("AWS", "other"),
    ]


def test_headings_can_be_plain_bold_or_markdown():
    for heading in ("What you\u2019ll need", "**Must have**", "## Minimum qualifications"):
        assert job_skills(job(f"Intro\n{heading}\n- Python"), []) == [("Python", "required")]


def test_a_line_that_names_a_skill_is_not_a_heading():
    description = "Requirements\n**Python**: 3+ years\n**Responsibilities**\n- Go services"
    assert job_skills(job(description), []) == [("Python", "required"), ("Go", "other")]


def test_skills_under_a_nice_to_have_heading_come_last():
    description = "Nice to have\n- Rust\nPreferred qualifications:\n- Scala\nResponsibilities:\n- Build APIs in Go"
    assert job_skills(job(description), []) == [("Go", "other"), ("Rust", "nice to have"), ("Scala", "nice to have")]


def test_a_skill_in_two_parts_counts_in_the_one_that_matters_more():
    description = "Nice to have:\n- Docker, Go and Python\nRequirements:\n- Go"
    assert job_skills(job(description, "Senior Python Engineer"), []) == [
        ("Go", "required"), ("Python", "other"), ("Docker", "nice to have"),
    ]


def test_a_line_can_say_its_skills_are_nice_to_have():
    description = "Requirements:\n- Go\n- Kubernetes is a plus\n- SQL"
    assert job_skills(job(description), []) == [("Go", "required"), ("SQL", "required"), ("Kubernetes", "nice to have")]


def test_a_resume_shows_a_skill_on_the_first_line_that_names_it():
    asked = [("Python", "required"), ("Kubernetes", "required"), ("PostgreSQL", "other"), ("Rust", "nice to have")]
    fit = resume_fit(Path("cv.txt"), RESUME, job(""), asked)
    assert fit.shown == [("Python", "Skills: Python, Django"), ("PostgreSQL", "Built APIs in python with Postgres on AWS")]
    assert fit.missing == [("Kubernetes", "required"), ("Rust", "nice to have")]


def test_a_long_resume_line_is_cut_around_the_skill():
    line = "Led a team of five engineers " * 4 + "and moved billing to Kubernetes, " + "saving money every month " * 4
    shown = resume_fit(Path("cv.txt"), line, job(""), [("Kubernetes", "other")]).shown[0][1]
    assert shown.startswith("...") and shown.endswith("...")
    assert "moved billing to Kubernetes" in shown
    assert len(shown) == SHOWN + 6


def test_a_resume_that_shows_more_of_the_job_fits_better():
    posting = job("Requirements:\n- Python\n- Kubernetes\nNice to have:\n- Rust")
    asked = job_skills(posting, [])
    more = resume_fit(Path("a.txt"), "Python and Kubernetes", posting, asked)
    less = resume_fit(Path("b.txt"), "Python and Rust", posting, asked)
    assert more.score > less.score


def test_required_skills_count_most_and_nice_to_have_ones_least():
    posting = job("We use Go\nRequirements:\n- Python\nNice to have:\n- Rust")
    asked = job_skills(posting, [])
    scores = [resume_fit(Path("cv.txt"), skill, posting, asked).score for skill in ("Python", "Go", "Rust")]
    assert scores[0] > scores[1] > scores[2]


def test_closer_words_decide_between_resumes_that_show_the_same_skills():
    posting = job("We build payment services in Python for banks")
    asked = job_skills(posting, [])
    close = resume_fit(Path("a.txt"), "Python payment services for banks", posting, asked)
    far = resume_fit(Path("b.txt"), "Python games for kids", posting, asked)
    assert close.score > far.score


def test_resumes_are_ranked_best_first_and_a_tie_keeps_their_order():
    resumes = {Path("resume.txt"): "Python", Path("backend.txt"): "Python and Kubernetes", Path("copy.txt"): "Python"}
    ranked = fits(job("Requirements:\n- Python\n- Kubernetes"), resumes, [])
    assert [fit.path.name for fit in ranked] == ["backend.txt", "resume.txt", "copy.txt"]


def test_your_resume_comes_with_the_text_of_each_version(tmp_path):
    (tmp_path / "backend.txt").write_text("Go and Kubernetes", encoding="utf-8")
    config = Config({"resume": "resume.txt", "resumes": ["backend.txt"]}, tmp_path)
    assert resume_texts(config, Profile(text="Python")) == {
        tmp_path / "resume.txt": "Python", tmp_path / "backend.txt": "Go and Kubernetes",
    }


def test_a_version_that_cant_be_read_is_left_out_unless_strict(tmp_path, caplog):
    config = Config({"resume": "resume.txt", "resumes": ["gone.pdf"]}, tmp_path)
    with pytest.raises(HirejutsuError, match="gone.pdf"):
        resume_texts(config, Profile(text="Python"))
    with caplog.at_level(logging.WARNING, logger="hirejutsu.fit"):
        assert resume_texts(config, Profile(text="Python"), strict=False) == {tmp_path / "resume.txt": "Python"}
    assert "Choosing the best resume without gone.pdf" in caplog.text


def test_the_reason_names_the_best_version_and_at_most_three_skills_it_misses():
    missing = [("Go", "required"), ("Kafka", "other"), ("Rust", "nice to have"), ("SQL", "other"), ("Docker", "other")]
    best = Fit(Path("backend.pdf"), missing=missing)
    assert reason(best, versions=True) == "Best resume: backend.pdf; missing: Go, Kafka, SQL"
    assert reason(Fit(Path("backend.pdf")), versions=True) == "Best resume: backend.pdf"


def test_with_one_resume_the_reason_only_says_what_it_misses():
    assert reason(Fit(Path("cv.pdf"), missing=[("Go", "required")]), versions=False) == "Missing from your resume: Go"
    assert reason(Fit(Path("cv.pdf"), missing=[("Rust", "nice to have")]), versions=False) == ""
