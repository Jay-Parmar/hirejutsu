import html
from datetime import date

import pytest
import yaml
from fakes import FIXTURES, fixture

from hirejutsu.config import Config, template
from hirejutsu.errors import ConfigError
from hirejutsu.models import Job, Match
from hirejutsu.outreach import mailto
from hirejutsu.referrals import (
    REFERRALS_DEFAULTS, Ask, Lead, Network, Referrer, html_page, load_network, markdown, message, read_connections,
    read_people, same_company, save_pages,
)

DAY = date(2026, 11, 10)

PRIYA = Referrer("Priya Sharma", "Razorpay", "SDE 2", "https://www.linkedin.com/in/priya-sharma-1a2b3c",
                 how="LinkedIn connection")
SKILLS = "Skills: Python, Django (2 of 9)"
PEOPLE = """\
- name: Rahul Verma
  company: Razorpay
  position: Engineering Manager
  link: https://www.linkedin.com/in/rahulverma
  email: rahul@example.com
  how: worked together at Josh Technology Group
- {name: Anita Rao, company: Globex}
"""


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("job, contact", [
    ("Razorpay Software Private Limited", "Razorpay"),
    ("Microsoft India (R&D) Pvt. Ltd.", "Microsoft"),
    ("ACME, Inc.", "acme"),
    ("Cisco Systems", "Cisco"),
    ("PhonePe", "Phone Pe"),
    ("Soci\u00e9t\u00e9 G\u00e9n\u00e9rale", "Societe Generale"),
])
def test_company_names_match_without_legal_and_filler_words(job, contact):
    assert same_company(job, contact)


@pytest.mark.parametrize("job, contact", [
    ("Meta", "Metamorphic"),
    ("Acme Robotics", "Acme"),
    ("Josh Technology Group", "Josh Software"),
    ("Pvt. Ltd.", "Private Limited"),
    ("", ""),
])
def test_other_companies_and_empty_names_do_not_match(job, contact):
    assert not same_company(job, contact)


def test_connections_are_read_from_the_linkedin_export():
    assert read_connections(FIXTURES / "linkedin_connections.csv") == [
        PRIYA,
        Referrer("Rahul Verma", "Microsoft India (R&D) Pvt. Ltd.", "Software Engineer, Azure",
                 "https://www.linkedin.com/in/rahulverma", "rahul.verma@example.com", "LinkedIn connection"),
        Referrer("Jos\u00e9 Mart\u00ednez", "Globex", "Data Engineer", "https://www.linkedin.com/in/josemartinez",
                 how="LinkedIn connection"),
    ]


def test_no_connections_file_means_no_connections(tmp_path):
    assert read_connections(tmp_path / "Connections.csv") == []


def test_an_export_without_the_notes_is_read_too(tmp_path):
    path = tmp_path / "Connections.csv"
    path.write_text("\ufeffFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
                    "Priya,Sharma,https://www.linkedin.com/in/priya-sharma-1a2b3c,,Razorpay,SDE 2,12 Mar 2024\n",
                    encoding="utf-8")
    assert read_connections(path) == [PRIYA]


def test_people_who_are_not_connections_are_read_from_people_yaml(tmp_path):
    assert read_people(write(tmp_path / "people.yaml", PEOPLE)) == [
        Referrer("Rahul Verma", "Razorpay", "Engineering Manager", "https://www.linkedin.com/in/rahulverma",
                 "rahul@example.com", "worked together at Josh Technology Group"),
        Referrer("Anita Rao", "Globex"),
    ]


def test_no_people_file_means_nobody(tmp_path):
    assert read_people(tmp_path / "people.yaml") == []
    assert read_people(write(tmp_path / "people.yaml", "# Nobody yet\n")) == []


@pytest.mark.parametrize("text, error", [
    ("name: Rahul Verma\ncompany: Razorpay\n", "must be a list of people"),
    ("- Rahul Verma\n", "Each person in .* needs a name and company"),
    ("- {name: Rahul Verma}\n", "Each person in .* needs a name and company"),
    ("- {name: Rahul Verma, company: Razorpay, title: SDE}\n", "Unknown setting 'title'"),
    ("- {name: [Rahul\n", "Cannot read"),
])
def test_mistakes_in_people_yaml_are_explained(tmp_path, text, error):
    with pytest.raises(ConfigError, match=error):
        read_people(write(tmp_path / "people.yaml", text))


def names(people):
    return [person.name for person in people]


def test_people_are_found_by_the_company_of_a_job():
    rahul = Referrer("Rahul Verma", "Microsoft")
    known = Network([PRIYA, rahul])
    assert known.at("Razorpay Software Private Limited") == [PRIYA]
    assert known.at("Microsoft India (R&D) Pvt. Ltd.") == [rahul]
    assert known.at("Globex") == []


def test_your_network_is_people_yaml_and_your_connections(tmp_path):
    write(tmp_path / "people.yaml", PEOPLE)
    write(tmp_path / "Connections.csv", fixture("linkedin_connections.csv"))
    known = load_network(Config({}, tmp_path))
    assert names(known.at("Razorpay")) == ["Rahul Verma", "Priya Sharma"]
    assert names(known.at("Globex")) == ["Anita Rao", "Jos\u00e9 Mart\u00ednez"]


def test_someone_in_both_files_is_listed_once(tmp_path):
    write(tmp_path / "people.yaml", "- {name: Priya Sharma, company: Razorpay Software, how: college friend}\n")
    write(tmp_path / "Connections.csv", fixture("linkedin_connections.csv"))
    known = load_network(Config({}, tmp_path))
    assert known.at("Razorpay") == [Referrer("Priya Sharma", "Razorpay Software", how="college friend")]


def test_the_files_can_have_other_names_and_places(tmp_path):
    export = write(tmp_path / "linkedin.csv", fixture("linkedin_connections.csv"))
    write(tmp_path / "friends.yaml", PEOPLE)
    config = Config({"referrals": {"connections": str(export), "people": "friends.yaml"}}, tmp_path / "home")
    assert names(load_network(config).at("Razorpay")) == ["Priya Sharma"]
    config = Config({"referrals": {"people": str(tmp_path / "friends.yaml")}}, tmp_path / "home")
    assert names(load_network(config).at("Razorpay")) == ["Rahul Verma"]


def test_without_the_files_you_know_nobody(tmp_path):
    known = load_network(Config({}, tmp_path))
    assert not known
    assert known.at("Razorpay") == []


def match(company, score):
    return Match(Job("greenhouse", company, "Backend Engineer", company, f"https://x/{company}"), score, [SKILLS])


def test_jobs_where_you_know_someone_move_up_and_say_so_first():
    ranked = Network([PRIYA], boost=0.1).rerank([match("Globex", 0.7), match("Razorpay Software", 0.65)])
    assert [(found.job.company, found.score) for found in ranked] == [("Razorpay Software", 0.75), ("Globex", 0.7)]
    assert ranked[0].reasons == ["You know Priya Sharma (SDE 2) here", SKILLS]
    assert ranked[1].reasons == [SKILLS]


def test_the_boost_keeps_scores_at_most_1():
    assert Network([PRIYA], boost=0.5).rerank([match("Razorpay", 0.8)])[0].score == 1


@pytest.mark.parametrize("people, reason", [
    ([Referrer("Rahul Verma", "Razorpay")], "You know Rahul Verma here"),
    ([PRIYA, Referrer("Rahul Verma", "Razorpay"), Referrer("Anita Rao", "Razorpay")], "You know 3 people here"),
])
def test_the_reason_names_one_person_or_counts_them(people, reason):
    assert Network(people).rerank([match("Razorpay", 0.5)])[0].reasons[0] == reason


def test_without_anyone_you_know_the_matches_stay_as_they_were():
    matches = [match("Globex", 0.7), match("Initech", 0.6)]
    assert Network([], boost=0.1).rerank(matches) == matches


def test_the_boost_comes_from_the_config(tmp_path):
    write(tmp_path / "people.yaml", PEOPLE)
    assert load_network(Config({}, tmp_path)).rerank([match("Razorpay", 0.5)])[0].score == 0.6
    config = Config({"referrals": {"boost": 0.25}}, tmp_path)
    assert load_network(config).rerank([match("Razorpay", 0.5)])[0].score == 0.75


def test_the_message_asks_for_a_referral_to_the_role():
    assert message(match("Razorpay", 0.8), PRIYA, 6, "Asha Rao") == (
        "Hi Priya,\n"
        "\n"
        "I hope you are doing well.\n"
        "I would like to apply for the Backend Engineer role at Razorpay (https://x/Razorpay).\n"
        "I have 6 years of experience, much of it with Python and Django, which the role asks for.\n"
        "Would you be open to referring me? I would be happy to send you my resume.\n"
        "\n"
        "Thanks,\n"
        "Asha Rao"
    )


def test_a_message_to_someone_found_by_the_search_opens_with_what_you_share():
    rohan = Referrer("Rohan Mehta", "Razorpay", opener="Like you, I went to Rungta College.")
    assert message(match("Razorpay", 0.8), rohan, 6, "Asha Rao").startswith(
        "Hi Rohan,\n\nLike you, I went to Rungta College.\nI would like to apply")


def test_the_message_stays_short():
    job = Job("workday", "1", "Senior Staff Backend Platform Engineer, Payments Infrastructure",
              "Microsoft India (R&D) Pvt. Ltd.", "https://microsoft.wd1.myworkdayjobs.com/en-US/External/job/1")
    pick = Match(job, 0.8, ["Skills: Python, PostgreSQL, Kubernetes (3 of 20)"])
    rahul = Referrer("Rahul Kumar Verma", "Microsoft",
                     opener="Like you, I went to Rungta College of Engineering and Technology.")
    assert len(message(pick, rahul, 12.5, "Asha Rao").split()) <= 80


def test_the_fit_line_is_left_out_when_skills_and_years_are_unknown():
    pick = Match(match("Razorpay", 0.8).job, 0.8, ["Posted today"])
    assert "experience" not in message(pick, PRIYA, None, "Asha Rao")


def test_without_your_name_the_message_ends_with_thanks():
    assert message(match("Razorpay", 0.8), PRIYA, 6, "").endswith("send you my resume.\n\nThanks,")


def lead(company, *people):
    pick = Match(Job("greenhouse", "1", "Backend Engineer", company, f"https://x/{company}", id=12), 0.8, [SKILLS])
    return Lead(pick, [Ask(person, message(pick, person, 6, "Asha Rao")) for person in people])


def test_markdown_lists_who_you_know_at_each_pick_with_a_message():
    text = markdown([lead("Razorpay", PRIYA)], DAY)
    assert text.startswith("# Referrals for 2026-11-10\n")
    assert "## 1. Backend Engineer at Razorpay\nhttps://x/Razorpay | via Greenhouse career pages | id 12\n" in text
    assert ("### Priya Sharma, SDE 2\n"
            "LinkedIn connection | [Profile](https://www.linkedin.com/in/priya-sharma-1a2b3c)\n") in text
    assert "```\nHi Priya,\n\nI hope you are doing well.\n" in text
    assert 'After asking: `hirejutsu referrals asked 12 "Priya Sharma"`' in text
    assert "Write email" not in text


def test_markdown_writes_an_email_to_people_with_an_address():
    rahul = Referrer("Rahul Verma", "Razorpay", email="rahul@example.com")
    found = lead("Razorpay", rahul)
    text = markdown([found], DAY)
    assert "### Rahul Verma\nrahul@example.com\n" in text
    link = mailto("rahul@example.com", "Referral for the Backend Engineer role at Razorpay", found.asks[0].text)
    assert f"[Write email]({link})" in text


def test_markdown_lists_picks_where_you_know_nobody_briefly():
    text = markdown([lead("Razorpay", PRIYA), lead("Globex")], DAY)
    assert text.endswith("## 2. Backend Engineer at Globex\nhttps://x/Globex | via Greenhouse career pages | id 12\n\n"
                         "Nobody you know here.\n")


def test_both_pages_say_who_you_asked_already():
    done = lead("Razorpay")
    done.asked = ["Priya Sharma"]
    text = markdown([done], DAY)
    assert text.endswith("| id 12\n\nAsked already: Priya Sharma\n")
    page = html_page([done], DAY)
    assert '<p class="asked">Asked already: Priya Sharma</p>' in page
    assert "Nobody you know here." not in page


def test_html_page_shows_who_you_know_with_a_message_to_copy():
    found = lead("Razorpay", PRIYA)
    page = html_page([found], DAY)
    assert "<title>Referrals for 2026-11-10</title>" in page
    assert "Tuesday, 10 November 2026" in page
    assert "1 person to ask" in page
    assert '<a href="https://x/Razorpay" target="_blank" rel="noopener noreferrer">Backend Engineer</a>' in page
    assert "<span>via Greenhouse career pages</span><span>id 12</span>" in page
    assert ('<h3><a href="https://www.linkedin.com/in/priya-sharma-1a2b3c" target="_blank" rel="noopener noreferrer">'
            "Priya Sharma</a>, SDE 2</h3>") in page
    assert '<p class="how">LinkedIn connection</p>' in page
    text = html.escape(found.asks[0].text)
    assert f'<pre class="draft">{text}</pre>' in page
    assert f'<button type="button" data-copy="{text}">Copy message</button>' in page
    command = "hirejutsu referrals asked 12 &quot;Priya Sharma&quot;"
    assert f'<code>{command}</code><button type="button" data-copy="{command}">Copy</button>' in page
    assert "mailto:" not in page


def test_html_page_writes_an_email_to_people_with_an_address():
    found = lead("Razorpay", Referrer("Rahul Verma", "Razorpay", email="rahul@example.com"))
    page = html_page([found], DAY)
    assert "<h3>Rahul Verma</h3>" in page
    link = mailto("rahul@example.com", "Referral for the Backend Engineer role at Razorpay", found.asks[0].text)
    assert f'<a class="open" href="{html.escape(link)}">Write email</a>' in page


def test_html_page_says_where_you_know_nobody():
    page = html_page([lead("Razorpay", PRIYA, Referrer("Rahul Verma", "Razorpay")), lead("Globex")], DAY)
    assert "2 people to ask" in page
    assert '<p class="nobody">Nobody you know here.</p>' in page
    assert "Nobody to ask yet" in html_page([lead("Globex")], DAY)


def test_html_page_escapes_what_it_shows():
    eve = Referrer('<b>Eve</b> "Ng"', "Razorpay", "<i>CTO</i>", "javascript:alert(1)", how="<script>alert(1)</script>")
    page = html_page([lead("Fish & Chips", eve)], DAY)
    assert "<b>Eve" not in page
    assert "&lt;b&gt;Eve&lt;/b&gt; &quot;Ng&quot;" in page
    assert "&lt;i&gt;CTO&lt;/i&gt;" in page
    assert "<script>alert(1)" not in page
    assert "Fish &amp; Chips" in page
    assert 'href="javascript:' not in page


def test_html_page_loads_nothing_from_the_internet():
    page = html_page([lead("Razorpay", PRIYA)], DAY)
    for loads in ("src=", "url(", "<link", "@import"):
        assert loads not in page


def test_the_pages_are_saved_next_to_the_daily_reports(tmp_path):
    paths = save_pages([lead("Razorpay", PRIYA)], Config({}, tmp_path), DAY)
    assert paths == [tmp_path / "reports" / "referrals-2026-11-10.md", tmp_path / "reports" / "referrals-2026-11-10.html"]
    assert paths[0].read_text(encoding="utf-8").startswith("# Referrals for 2026-11-10")
    assert paths[1].read_text(encoding="utf-8").startswith("<!doctype html>")


def test_starter_config_has_the_referrals_defaults():
    assert yaml.safe_load(template())["referrals"] == REFERRALS_DEFAULTS
