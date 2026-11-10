import pytest

from hirejutsu.eligibility import missing_language


@pytest.mark.parametrize("text, language", [
    ("Fluent German", "German"),
    ("German (C1)", "German"),
    ("Native-level Japanese", "Japanese"),
    ("Business fluency in French", "French"),
    ("You must speak Dutch.", "Dutch"),
    ("Spanish is required.", "Spanish"),
])
def test_languages_a_job_requires(text, language):
    assert missing_language(f"Python developer.\n{text}\nGreat team.", ["English"]) == language


def test_languages_you_speak_are_fine():
    assert missing_language("Fluent English and German", ["english", "German"]) == ""


@pytest.mark.parametrize("text", [
    "German is a plus.",
    "Fluent German would be nice to have.",
    "Bonus: native Japanese",
    "Fluent French preferred",
    "Dutch is an advantage.",
    "Fluent Spanish is desirable.",
    "No German required.",
    "Fluent English, German is a plus.",
])
def test_languages_a_job_only_likes_are_fine(text):
    assert missing_language(text, ["English"]) == ""


def test_an_optional_language_leaves_the_required_one():
    assert missing_language("Fluent German, English is a plus.", ["English"]) == "German"


def test_jobs_without_languages_are_fine():
    assert missing_language("We need 5 years of Python. Experience with AWS is required.", ["English"]) == ""
