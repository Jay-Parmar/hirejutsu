from fakes import fixture

from hirejutsu.bank import from_resume


def test_the_summary_and_skills_of_a_resume_go_to_the_bank():
    bank, _ = from_resume(fixture("resume_sample.txt"))
    assert bank.summaries == ["Backend engineer with 6+ years of experience building payment APIs in Python and Go."]
    assert bank.skills == {
        "Languages": ["Python", "Go", "SQL", "JavaScript"],
        "Developer Tools": ["Git", "Docker", "Kubernetes", "Linux", "Jira"],
    }


def test_a_summary_paragraph_becomes_one_line_and_each_bullet_another():
    bank, _ = from_resume("## Profile\nBackend engineer who builds payment APIs\nin Python and Go.\n- Led a team of five.")
    assert bank.summaries == ["Backend engineer who builds payment APIs in Python and Go.", "Led a team of five."]


def test_skills_without_groups_are_one_list():
    bank, _ = from_resume("SKILLS:\nPython, Go, AWS (EKS, RDS)\n\N{BULLET} Docker | Kubernetes")
    assert bank.skills == {"": ["Python", "Go", "AWS (EKS, RDS)", "Docker", "Kubernetes"]}


def test_a_skill_line_that_wraps_stays_in_its_group():
    bank, _ = from_resume("Skills & Tools\nLanguages: Python, Go,\nRust\nTools: Git\nJira")
    assert bank.skills == {"Languages": ["Python", "Go", "Rust"], "Tools": ["Git"], "Other": ["Jira"]}


def test_lines_under_headings_the_bank_has_no_place_for_are_left_over():
    _, left = from_resume("Asha Rao\nasha@example.com\nCERTIFICATIONS\nAWS Certified Developer, 2023\nAwards:\n- Hackathon winner")
    assert left == ["AWS Certified Developer, 2023", "- Hackathon winner"]
