from datetime import datetime, timezone

import pytest
from fakes import fixture

from hirejutsu.bank import load_bank
from hirejutsu.cli import main
from hirejutsu.models import Job, Match
from hirejutsu.store import Store

BANK = """
summaries:
  - Backend engineer who builds payment APIs in Python.
skills:
  Languages: [Go, Python]
work:
  - title: Senior Engineer
    company: Globex
    start: 2021-04
    end:
    bullets:
      - Built payment APIs in Python and Django.
      - Ran the book club.
"""
ACME = Job("greenhouse", "1", "Backend Engineer", "Acme", "https://acme.com/jobs/1",
           description="Python, Django and Kafka.")
INITECH = Job("lever", "2", "Platform Engineer", "Initech", "https://jobs.lever.co/initech/2", description="Go")


@pytest.fixture
def home(tmp_path):
    (tmp_path / "resume.txt").write_text("Backend Engineer, Globex, 2018 - 2024\nPython developer", encoding="utf-8")
    (tmp_path / "config.yaml").write_text("resume: resume.txt\n", encoding="utf-8")
    (tmp_path / "applicant.yaml").write_text("first_name: Asha\nlast_name: Rao\nemail: asha@example.com\n",
                                             encoding="utf-8")
    (tmp_path / "resume.yaml").write_text(BANK, encoding="utf-8")
    with Store(tmp_path / "hirejutsu.db") as store:
        store.upsert_jobs([ACME, INITECH], datetime.now(timezone.utc))
    return tmp_path


def run(home, *args):
    return main(["--home", str(home), "tailor", *args])


def today():
    return datetime.now().astimezone().date().isoformat()


def test_tailor_writes_a_resume_and_cover_note_for_a_saved_job(home, capsys):
    assert run(home, "1") == 0
    folder = home / "tailored"
    names = [f"Asha_Rao_Resume_Acme_{today()}.docx", f"Asha_Rao_Resume_Acme_{today()}.md",
             f"Asha_Rao_Cover_Note_Acme_{today()}.txt", f"Asha_Rao_Cover_Note_Acme_{today()}.docx"]
    assert sorted(path.name for path in folder.iterdir()) == sorted(names)
    out = capsys.readouterr().out
    assert all(f"Saved {folder / name}" in out for name in names)
    resume = (folder / names[1]).read_text(encoding="utf-8")
    assert resume.startswith("# Asha Rao\n\nasha@example.com\n")
    assert "- Built payment APIs in Python and Django.\n" in resume
    note = (folder / names[2]).read_text(encoding="utf-8")
    assert "I would like to apply for the Backend Engineer role at Acme. I have 6 years of experience." in note


def test_tailor_says_what_it_chose(home, capsys):
    assert run(home, "1") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == [
        "Backend Engineer at Acme (id 1)",
        "Skills matched: Backend Development, Python, Django (3 of the job's 4)",
        "Not on the resume: Apache Kafka",
        "Senior Engineer at Globex: 2 of 2 bullets",
        "About 14 of 52 lines",
    ]


def test_tailor_says_when_the_job_names_no_skills(home, capsys):
    with Store(home / "hirejutsu.db") as store:
        store.upsert_jobs([Job("linkedin", "3", "Engineer", "Hooli", "https://hooli.com/jobs/3")],
                          datetime.now(timezone.utc))
    assert run(home, "3") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "The job names none of the skills hirejutsu knows or your bank lists."


def test_a_job_with_one_bullet_says_so_in_the_singular(home, capsys):
    (home / "resume.yaml").write_text("work:\n  - {title: Engineer, bullets: [Wrote Python.]}\n", encoding="utf-8")
    assert run(home, "1") == 0
    assert "Engineer: 1 of 1 bullet\n" in capsys.readouterr().out


def test_tailor_warns_when_the_resume_runs_over_a_page(home, capsys):
    (home / "config.yaml").write_text("resume: resume.txt\ntailor:\n  max_lines: 10\n", encoding="utf-8")
    assert run(home, "1") == 0
    out = capsys.readouterr().out
    assert "Senior Engineer at Globex: 1 of 2 bullets" in out
    assert "About 13 lines, more than the 10 of one page. Shorten some bullets in resume.yaml." in out


def test_tailor_takes_todays_pick_numbers(home):
    with Store(home / "hirejutsu.db") as store:
        store.record_picks(datetime.now().astimezone().date(), [Match(store.get_job(2), 0.5, [])])
    assert run(home, "-t", "1") == 0
    assert (home / "tailored" / f"Asha_Rao_Resume_Initech_{today()}.docx").exists()


def test_tailor_needs_a_job(home, capsys):
    assert run(home) == 1
    assert "hirejutsu tailor 42" in capsys.readouterr().out


def test_tailor_without_a_bank_says_how_to_start_it(home, capsys):
    (home / "resume.yaml").unlink()
    assert run(home, "1") == 1
    out = capsys.readouterr().out
    assert f"No bullets at {home / 'resume.yaml'} yet. Run 'hirejutsu tailor --init'" in out


def test_init_starts_the_bank_from_your_resume(home, capsys):
    (home / "resume.yaml").unlink()
    (home / "resume.txt").write_text(fixture("resume_sample.txt") + "AWARDS\nHackathon winner\n", encoding="utf-8")
    assert run(home, "--init") == 0
    out = capsys.readouterr().out
    assert f"Created {home / 'resume.yaml'} from your resume: 4 jobs, 6 bullets, 0 projects and 1 school." in out
    assert "It ends with 1 line from your resume that fit no section, as comments." in out
    assert "check the file" in out
    assert load_bank(home / "resume.yaml").work[1].company == "Globex Corp"


def test_init_never_writes_over_the_bank(home, capsys):
    assert run(home, "--init") == 1
    assert "left as it is" in capsys.readouterr().out
    assert (home / "resume.yaml").read_text(encoding="utf-8") == BANK


def test_an_unknown_job_is_reported(home, capsys):
    assert run(home, "99") == 1
    assert "No job with id 99" in capsys.readouterr().out
    assert not (home / "tailored").exists()


def test_a_missing_name_is_pointed_out(home, capsys):
    (home / "applicant.yaml").unlink()
    assert run(home, "1") == 0
    assert "hirejutsu applicant --edit" in capsys.readouterr().out
    assert (home / "tailored" / f"Resume_Acme_{today()}.docx").exists()


def test_tailor_needs_bullets_in_the_bank(home, capsys):
    (home / "resume.yaml").write_text("summaries: [Backend engineer.]\nwork:\n  - {title: Engineer}\n",
                                      encoding="utf-8")
    assert run(home, "1") == 1
    assert f"No bullets in {home / 'resume.yaml'} yet. Add yours under work." in capsys.readouterr().out
    assert not (home / "tailored").exists()


def test_a_mistake_in_the_bank_is_an_error(home, capsys):
    (home / "resume.yaml").write_text("work: Acme\n", encoding="utf-8")
    assert run(home, "1") == 2
    assert "'work' in" in capsys.readouterr().out
