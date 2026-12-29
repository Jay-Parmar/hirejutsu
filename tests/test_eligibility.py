import pytest

from hirejutsu.eligibility import max_notice_days, missing_language, notice_days, work_places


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


@pytest.mark.parametrize("text, days", [
    ("Immediate joiners only", 0),
    ("Only immediate joiners.", 0),
    ("Notice period of up to 30 days", 30),
    ("Notice period: 0-15 days", 15),
    ("Candidates who can join within 15 days", 15),
    ("Max 30 days notice", 30),
    ("Notice period: 15 days or less", 15),
    ("Candidates with 15 days or less notice", 15),
    ("Notice Period: Immediate to 30 days", 30),
    ("Immediate joiners or 15 days notice", 15),
    ("Can join within a month.", 30),
    ("NP: 1-2 months", 60),
])
def test_longest_notice_a_job_accepts(text, days):
    assert max_notice_days(f"Python developer.\n{text}\nGreat team.") == days


@pytest.mark.parametrize("text", [
    "Immediate joiners preferred",
    "Immediate joiners will be given priority.",
    "Notice period: 60 days (negotiable)",
    "We can buy out your notice period.",
    "Join our team and make an immediate impact.",
    "15 days or less",
    "Python developer with 5 years of experience.",
])
def test_jobs_without_a_clear_notice_limit(text):
    assert max_notice_days(text) is None


def test_a_preferred_notice_leaves_the_limit():
    assert max_notice_days("Immediate joiners preferred, notice period up to 30 days") == 30


@pytest.mark.parametrize("answer, days", [
    ("60 days", 60),
    ("2 months", 60),
    ("8 weeks", 56),
    ("Immediate", 0),
    ("30", 30),
    ("1.5 months", 45),
    ("One month", 30),
])
def test_your_notice_period_from_an_answer(answer, days):
    assert notice_days(answer) == days


@pytest.mark.parametrize("answer", ["", "Serving notice", "Yes"])
def test_unclear_answers_give_no_notice_period(answer):
    assert notice_days(answer) is None


@pytest.mark.parametrize("text, places", [
    ("Must be authorized to work in the US.", ["the US"]),
    ("Must be authorized to work in the US with no visa sponsorship.", ["the US"]),
    ("Must be authorized to work in the US and we do not sponsor visas.", ["the US"]),
    ("Must be located in Canada but no relocation is offered.", ["Canada"]),
    ("Must be based in the UK with German preferred.", ["the UK"]),
    ("Candidates must be eligible to work in the UK.", ["the UK"]),
    ("Legally authorized to work in the United States or Canada", ["the United States or Canada"]),
    ("Applicants must be authorized to work for any employer in the U.S.", ["the U.S."]),
    ("You must have the right to work in Australia.", ["Australia"]),
    ("We do not sponsor visas, so you must be authorized to work in the US.", ["the US"]),
    ("Must be located in Canada.", ["Canada"]),
    ("You must be based in the EU.", ["the EU"]),
    ("Applicants must reside in Germany.", ["Germany"]),
    ("This role is open to candidates located in North America.", ["North America"]),
    ("We can only hire in the US and Canada.", ["the US and Canada"]),
])
def test_places_a_job_limits_applicants_to(text, places):
    assert work_places(f"Python developer.\n{text}\nGreat team.") == places


@pytest.mark.parametrize("text", [
    "We have offices in the US and Europe.",
    "Our customers in the US love us.",
    "No visa sponsorship.",
    "We are a company based in the EU.",
    "Must be eligible to work for us.",
    "Authorization to work in the UK is preferred.",
    "Authorization to work in the UK is not required.",
    "Security clearance is a plus but no prior experience is needed.",
    "You don't need to be located in the US.",
])
def test_phrases_that_dont_limit_who_may_apply(text):
    assert work_places(text) == []


@pytest.mark.parametrize("text, places", [
    ("US citizens only.", ["the US"]),
    ("Must be a U.S. citizen.", ["the U.S."]),
    ("U.S. Citizenship required.", ["the U.S."]),
    ("Must be a Canadian citizen.", ["Canada"]),
    ("This position is only open to residents of Canada.", ["Canada"]),
    ("Open to US-based candidates only.", ["the US"]),
    ("Open to green card holders.", ["the US"]),
    ("US work authorization required.", ["the US"]),
    ("Software Engineer (US Citizens Only)", ["the US"]),
])
def test_citizenship_and_residence_limits(text, places):
    assert work_places(text) == places


@pytest.mark.parametrize("text", [
    "We welcome applicants regardless of citizenship status.",
    "H1B and green card holders welcome.",
    "California residents: see our privacy notice.",
])
def test_citizenship_mentions_that_dont_limit_who_may_apply(text):
    assert work_places(text) == []


@pytest.mark.parametrize("text, places", [
    ("Active security clearance required.", ["the US"]),
    ("Must hold an active TS/SCI clearance.", ["the US"]),
    ("Must hold UK security clearance.", ["the UK"]),
    ("Eligible for Australian security clearance (Baseline).", ["Australia"]),
])
def test_a_security_clearance_limits_applicants_to_its_country(text, places):
    assert work_places(text) == places


@pytest.mark.parametrize("text", [
    "No security clearance required.",
    "This role does not require a security clearance.",
    "Ability to obtain a security clearance is a plus.",
])
def test_clearances_a_job_does_not_need(text):
    assert work_places(text) == []


@pytest.mark.parametrize("text", [
    "Must be located in the Eastern Time Zone.",
    "Must be located in EST or PST.",
    "You should be based in Pacific time.",
    "Must reside in IST hours.",
])
def test_time_zones_are_not_places(text):
    assert work_places(text) == []


def test_full_time_is_not_a_time_zone():
    text = "Must be authorized to work in the United States on a full-time basis."
    assert work_places(text) == ["the United States"]
