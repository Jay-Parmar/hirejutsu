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


def test_jobs_without_languages_are_fine():
    assert missing_language("We need 5 years of Python. Experience with AWS is required.", ["English"]) == ""
