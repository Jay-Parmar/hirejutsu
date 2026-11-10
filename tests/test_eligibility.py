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


@pytest.mark.parametrize("text, spoken", [
    ("Fluent Mandarin", ["English", "Chinese"]),
    ("Fluent Chinese", ["mandarin"]),
    ("Native Farsi", ["Persian"]),
])
def test_other_names_for_a_language_you_speak_are_fine(text, spoken):
    assert missing_language(text, spoken) == ""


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


@pytest.mark.parametrize("text, language", [
    ("Fluent in English, German and French", "German"),
    ("Must be fluent in English, Spanish and Portuguese.", "Spanish"),
    ("Fluent in English, Dutch, Danish and Swedish", "Dutch"),
])
def test_languages_listed_after_a_required_one_are_required(text, language):
    assert missing_language(text, ["English"]) == language


@pytest.mark.parametrize("text, spoken, missing", [
    ("Fluent English or German", ["English"], ""),
    ("Fluent German/French", ["French"], ""),
    ("Fluent in English, German or French", ["English"], ""),
    ("Fluent German or French", ["English"], "German or French"),
    ("Native or fluent German and good English", ["English"], "German"),
])
def test_a_job_may_take_any_of_several_languages(text, spoken, missing):
    assert missing_language(text, spoken) == missing


@pytest.mark.parametrize("text, missing", [
    ("Nice to have:\n- Fluent German\n- Kubernetes", ""),
    ("**Bonus points**\n- Native Japanese", ""),
    ("### Preferred qualifications\n- Fluency in Dutch", ""),
    ("Nice to have\n- Kubernetes\n- Fluent German", ""),
    ("Requirements:\n- Fluent German\nNice to have:\n- French (C1)", "German"),
    ("Nice to have:\n- Kubernetes\nRequirements:\n- Fluent German", "German"),
])
def test_languages_under_a_nice_to_have_heading_are_optional(text, missing):
    assert missing_language(text, ["English"]) == missing


@pytest.mark.parametrize("text", [
    "We are based in Germany. Fluent English required.",
    "We are a German company and fluent English is a must.",
    "Experience with the German market is required.",
    "Our customers in Spain need fluent English support.",
    "Support our German-speaking customers in fluent English.",
    "Must know Go and Rust.",
    "Polish the UI and fix bugs. Strong product polish is a must.",
])
def test_countries_markets_and_programming_languages_are_not_spoken_languages(text):
    assert missing_language(text, ["English"]) == ""


def test_language_names_count_only_when_capitalized():
    assert missing_language("FLUENT GERMAN REQUIRED", ["English"]) == "German"
    assert missing_language("fluent german required", ["English"]) == ""


def test_jobs_without_languages_are_fine():
    assert missing_language("We need 5 years of Python. Experience with AWS is required.", ["English"]) == ""
